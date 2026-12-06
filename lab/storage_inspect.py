import json
import logging

from threading import Event

from mm_edge.config.paths import (
    get_config_dir,
    get_data_dir,
    prepare_storage_config
)
from mm_edge.storage.event_storage_factory import create_event_storage

logging.basicConfig(level=logging.INFO)

def main() -> None:
    config_path = get_config_dir() / "mm_gateway.json"

    with config_path.open(encoding="utf-8") as file:
        gateway_config = json.load(file)

    data_dir = get_data_dir()

    # The inspectpr must use the same storage configuration as the actual gateway
    storage_config = prepare_storage_config(gateway_config, data_dir)

    print(f"SQLite storage directory: {data_dir}")

    stop_event = Event()

    storage = create_event_storage(config=storage_config, main_stop_event=stop_event)

    try:
        print(f"Backlog before read: {storage.len()}")

        event_pack = storage.get_event_pack()

        print(f"Pack size: {len(event_pack)}")

        for index, event in enumerate(event_pack[:3], start=1):
            print(f"\n--- Event {index} ---")
            print(event)

        answer = input("\nAcknowledge this pack and delete it from storage? [y/N]: ")

        if answer.strip().lower() == "y":
            storage.event_pack_processing_done()

            print(f"Pack acknowledged. Backlog now: {storage.len()}")

        else:
            print("Pack NOT acknowledged; events remain available.")

    finally:
        stop_event.set()
        storage.stop()

if __name__ == "__main__":
    main()