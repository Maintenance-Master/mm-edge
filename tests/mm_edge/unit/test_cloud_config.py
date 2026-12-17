import copy

import pytest

from mm_edge.main import prepare_cloud_config
# python -m pytest tests/mm_edge/unit -v

@pytest.fixture
def gateway_config(tmp_path):
    # Create a dummy CA certificate file for config preparation.
    # No real TLS connection is performed in these unit tests.
    ca_file = tmp_path / "ca.crt"
    ca_file.write_text("dummy-test-certificate", encoding="utf-8")

    return {
        "cloud": {
            "host": "localhost",
            "port": 8883,
            "caCertificate": "ca.crt",
            "passwordFile": "mqtt_password",
        }
    }


def test_password_file_path_resolved(tmp_path, gateway_config):
    password_file = tmp_path / "mqtt_password"
    password_file.write_text("test-password", encoding="utf-8")

    config = prepare_cloud_config(
        copy.deepcopy(gateway_config),
        tmp_path,
    )

    assert config["passwordFile"] == str(password_file.resolve())


def test_missing_password_file_rejected(tmp_path, gateway_config):
    with pytest.raises(FileNotFoundError):
        prepare_cloud_config(
            copy.deepcopy(gateway_config),
            tmp_path,
        )


@pytest.mark.parametrize(
    "invalid_filename",
    [
        "../mqtt_password",
        "subfolder/mqtt_password",
        "/tmp/mqtt_password",
    ],
)
def test_invalid_password_file_path_rejected(tmp_path, gateway_config, invalid_filename):
    gateway_config["cloud"]["passwordFile"] = invalid_filename

    with pytest.raises(ValueError):
        prepare_cloud_config(gateway_config, tmp_path,)
