import json
import logging
import logging.config
import os
import signal

from contextlib import ExitStack
from pathlib import Path
from threading import Event

from thingsboard_gateway.connectors.modbus.modbus_connector import (
    AsyncModbusConnector,
)

from mm_edge.cloud.cloud_publisher_worker import CloudPublisherWorker
from mm_edge.cloud.mqtt_cloud_client import MqttCloudClient
from mm_edge.config.paths import (
    get_config_dir,
    get_data_dir,
    get_secrets_dir,
    get_logs_dir,
    prepare_storage_config
)
from mm_edge.diagnostics.storage_diagnostics import StorageDiagnostics
from mm_edge.facade.gateway_facade import MMGatewayFacade
from mm_edge.health.gateway_health import GatewayHealth
from mm_edge.health.heartbeat_worker import HeartbeatWorker
from mm_edge.identity.gateway_identity import GatewayIdentity
from mm_edge.pipeline.incoming_queue import IncomingTelemetryQueue
from mm_edge.pipeline.telemetry_worker import TelemetryWorker
from mm_edge.storage.event_storage_factory import create_event_storage
from mm_edge.telemetry.converted_data_converter import ConvertedDataConverter
from mm_edge.telemetry.envelope_factory import MMTelemetryEnvelopeFactory
from mm_edge.telemetry.serialization import MMTelemetrySerializer


PROJECT_ROOT = Path(__file__).resolve().parent.parent
LOGGER = logging.getLogger("mm_edge.main")


# --------------------------------------------------
# Configuration helpers
# --------------------------------------------------


def load_json(path: Path) -> dict:
    with path.open(encoding="utf-8") as file:
        return json.load(file)


def configure_logging(config_dir: Path, logs_dir: Path) -> None:
    logs_dir.mkdir(parents=True, exist_ok=True)

    os.environ["TB_GW_LOGS_PATH"] = str(logs_dir)

    config = load_json(config_dir / "logging.json")

    config["handlers"]["connectorsFile"]["filename"] = str(
        logs_dir / "connectors.log"
    )
    config["handlers"]["mmEdgeFile"]["filename"] = str(
        logs_dir / "mm_edge.log"
    )

    logging.config.dictConfig(config)

def prepare_cloud_config(
    gateway_config: dict,
    secrets_dir: Path,
) -> dict:
    config = gateway_config["cloud"].copy()

    ca_filename = Path(config["caCertificate"])

    if ca_filename.is_absolute() or ca_filename.name != str(ca_filename):
        raise ValueError("cloud.caCertificate must be a filename, not a path")

    ca_path = secrets_dir / ca_filename

    if not ca_path.is_file():
        raise FileNotFoundError(
            f"MQTT CA certificate not found: {ca_path}"
        )

    config["caCertificate"] = str(ca_path.resolve())

    password_filename = config.get("passwordFile")

    if password_filename:
        password_name = Path(password_filename)

        if (password_name.is_absolute() or password_name.name != str(password_name)):
            raise ValueError("cloud.passwordFile must be a filename, not a path")

        password_path = secrets_dir / password_name

        if not password_path.is_file():
            raise FileNotFoundError(f"MQTT password file not found: {password_path}")

        config["passwordFile"] = str(password_path.resolve())

    return config


# --------------------------------------------------
# Application lifecycle
# --------------------------------------------------

def register_shutdown_signals(shutdown_event: Event) -> None:
    def request_shutdown(signum, frame):
        shutdown_event.set()

    signal.signal(signal.SIGINT, request_shutdown)
    signal.signal(signal.SIGTERM, request_shutdown)


def main() -> None:
    shutdown_event = Event()
    main_stop_event = Event()

    config_dir = get_config_dir()
    data_dir = get_data_dir()
    secrets_dir = get_secrets_dir()
    logs_dir = get_logs_dir()

    configure_logging(config_dir, logs_dir)
    register_shutdown_signals(shutdown_event)

    LOGGER.info("MM Edge starting...")
    LOGGER.info("Logging directory: %s", logs_dir)

    gateway_config = load_json(config_dir / "mm_gateway.json")
    modbus_config = load_json(config_dir / "modbus.json")

    storage_config = prepare_storage_config(
        gateway_config,
        data_dir,
    )
    cloud_config = prepare_cloud_config(
        gateway_config,
        secrets_dir,
    )

    LOGGER.info("SQLite storage directory: %s", data_dir)
    LOGGER.info(
        "MQTT CA certificate: %s",
        cloud_config["caCertificate"],
    )

    gateway_identity = GatewayIdentity(
        organization_id=gateway_config["organizationId"],
        site_id=gateway_config["siteId"],
        gateway_id=gateway_config["gatewayId"],
    )

    gateway_health = GatewayHealth()

    # Register cleanup in the opposite order from startup.
    with ExitStack() as cleanup:

        event_storage = create_event_storage(
            config=storage_config,
            main_stop_event=main_stop_event,
        )

        def stop_storage():
            main_stop_event.set()
            event_storage.stop()

        cleanup.callback(stop_storage)

        diagnostics_config = gateway_config.get("diagnostics", {})

        storage_diagnostics = StorageDiagnostics(
            event_storage=event_storage,
            health=gateway_health,
            interval_seconds=diagnostics_config.get(
                "storage_log_interval_seconds",
                10,
            ),
        )

        cloud_client = MqttCloudClient(
            config=cloud_config,
            gateway_identity=gateway_identity,
            health=gateway_health,
        )

        cloud_publisher = CloudPublisherWorker(
            event_storage=event_storage,
            cloud_client=cloud_client,
            health=gateway_health,
            retry_delay_seconds=cloud_config.get(
                "retryDelaySeconds",
                3,
            ),
        )

        heartbeat_worker = HeartbeatWorker(
            cloud_client=cloud_client,
            health=gateway_health,
            gateway_identity=gateway_identity,
            interval_seconds=cloud_config.get(
                "heartbeatIntervalSeconds",
                10,
            ),
        )

        incoming_queue = IncomingTelemetryQueue()

        telemetry_worker = TelemetryWorker(
            incoming_queue=incoming_queue,
            converter=ConvertedDataConverter(),
            envelope_factory=MMTelemetryEnvelopeFactory(
                gateway_identity=gateway_identity
            ),
            serializer=MMTelemetrySerializer(),
            event_storage=event_storage,
        )

        facade = MMGatewayFacade(
            incoming_queue=incoming_queue,
        )

        connector = AsyncModbusConnector(
            facade,
            modbus_config,
            "modbus",
        )
        connector.name = "Modbus Connector"

        try:
            # Start consumers and supporting services
            # before opening the telemetry source.
            cloud_client.start()
            cleanup.callback(cloud_client.stop)

            cloud_publisher.start()
            cleanup.callback(cloud_publisher.stop)

            heartbeat_worker.start()
            cleanup.callback(heartbeat_worker.stop)

            storage_diagnostics.start()
            cleanup.callback(storage_diagnostics.stop)

            telemetry_worker.start()
            cleanup.callback(telemetry_worker.stop)

            connector.open()
            cleanup.callback(connector.close)

            LOGGER.info("MM Edge started")

            while not shutdown_event.wait(timeout=0.5):
                pass

        finally:
            LOGGER.info("Stopping MM Edge...")

    LOGGER.info("MM Edge stopped.")


if __name__ == "__main__":
    main()
