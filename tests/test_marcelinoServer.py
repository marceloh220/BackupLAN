import json
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import marcelinoServer


class MqttPublisherTests(unittest.TestCase):
    def test_file_writer_returns_the_json_it_published(self):
        status = {"hostname": "nas", "cpu_percent": 12.5}

        with tempfile.TemporaryDirectory() as directory:
            output_path = Path(directory) / "status.json"
            with patch.object(marcelinoServer, "collect_status", return_value=status):
                result = marcelinoServer.publish_status(output_path)

            self.assertEqual(result, status)
            self.assertEqual(json.loads(output_path.read_text(encoding="utf-8")), status)

    def test_publishes_status_json_with_qos_one_and_waits_for_ack(self):
        status = {"hostname": "nas", "cpu_percent": 12.5}
        published = {}

        class FakeInfo:
            rc = 0

            def __init__(self):
                self.published = False

            def is_published(self):
                return self.published

        info = FakeInfo()

        class FakeClient:
            connected = False

            def username_pw_set(self, username, password):
                published["credentials"] = (username, password)

            def connect(self, host, port, keepalive):
                published["connection"] = (host, port, keepalive)

            def publish(self, topic, payload, qos):
                if not self.connected:
                    raise AssertionError("publish called before CONNACK")
                published.update(topic=topic, payload=payload, qos=qos)
                return info

            def loop(self, timeout):
                self.connected = True
                if "topic" in published:
                    info.published = True
                published["loop_count"] = published.get("loop_count", 0) + 1
                return 0

            def is_connected(self):
                return self.connected

            def disconnect(self):
                published["disconnected"] = True

        paho = types.ModuleType("paho")
        paho.__path__ = []
        paho_mqtt = types.ModuleType("paho.mqtt")
        paho_mqtt.__path__ = []
        mqtt_client = types.ModuleType("paho.mqtt.client")
        mqtt_client.Client = FakeClient
        mqtt_client.MQTT_ERR_SUCCESS = 0
        mqtt_client.MQTTException = Exception

        with patch.dict(sys.modules, {
            "paho": paho,
            "paho.mqtt": paho_mqtt,
            "paho.mqtt.client": mqtt_client,
        }):
            marcelinoServer.publish_mqtt_status(
                status, "127.0.0.1", 1883, "marcelino/nas/status", "user", "secret"
            )

        self.assertEqual(published["connection"], ("127.0.0.1", 1883, 10))
        self.assertEqual(published["topic"], "marcelino/nas/status")
        self.assertEqual(json.loads(published["payload"]), status)
        self.assertEqual(published["qos"], 1)
        self.assertEqual(published["credentials"], ("user", "secret"))
        self.assertGreaterEqual(published["loop_count"], 2)
        self.assertTrue(published["disconnected"])
