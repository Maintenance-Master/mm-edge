import pytest

from mm_edge.cloud.mqtt_cloud_client import MqttCloudClient
from mm_edge.identity.gateway_identity import GatewayIdentity
from mm_edge.health.gateway_health import GatewayHealth

@pytest.fixture
def mqtt_config(tmp_path):
    return {
        "host": "localhost",
        "port": 8883,
        "caCertificate": "unused-in-unit-test",
        "passwordFile": str(tmp_path / "mqtt_password"),
        "passwordEnvironmentVariable": "MM_MQTT_PASSWORD",
    }

@pytest.fixture
def create_client(monkeypatch):
    # Bypass real TLS  initialization
    monkeypatch.setattr(MqttCloudClient, "_configure_tls", lambda self: None)

    identity = GatewayIdentity(
        organization_id="11111111-1111-4111-8111-111111111111",
        site_id="22222222-2222-4222-8222-222222222222",
        gateway_id="33333333-3333-4333-8333-333333333333",
    )

    def factory(config):
        return MqttCloudClient(
            config,
            identity,
            GatewayHealth()
        )

    return factory

def test_password_loaded_from_file(tmp_path, mqtt_config, create_client):
    (tmp_path / "mqtt_password").write_text("file-password", encoding="utf-8")

    client = create_client(mqtt_config)

    assert client._password == "file-password"

def test_file_takes_priority_over_environment(tmp_path, mqtt_config, create_client, monkeypatch):
    (tmp_path / "mqtt_password").write_text("file-password", encoding="utf-8")

    monkeypatch.setenv("MM_MQTT_PASSWORD", "wrong-env-password")

    client = create_client(mqtt_config)

    assert client._password == "file-password"

def test_missing_file_does_not_fallback(mqtt_config, create_client, monkeypatch):
    monkeypatch.setenv("MM_MQTT_PASSWORD", "env-password")

    with pytest.raises(FileNotFoundError):
        create_client(mqtt_config)

def test_empty_password_file_rejected(tmp_path, mqtt_config, create_client):
    (tmp_path / "mqtt_password").write_text("", encoding="utf-8")

    with pytest.raises(RuntimeError):
        create_client(mqtt_config)

def test_environment_fallback(mqtt_config, create_client, monkeypatch):
    mqtt_config.pop("passwordFile")

    monkeypatch.setenv("MM_MQTT_PASSWORD", "env-password")

    client = create_client(mqtt_config)

    assert client._password == "env-password"

def test_trailing_newline_removed(tmp_path, mqtt_config, create_client):
    (tmp_path / "mqtt_password").write_text("file-password\r\n", encoding="utf-8")

    client = create_client(mqtt_config)

    assert client._password == "file-password"