import json
import unittest

from research.session_index import decode_observation, encode_observation, DENSE_FIELDS


class SessionCodecTests(unittest.TestCase):
    def test_roundtrip_and_retains_extra_channels(self):
        for channel, fields in DENSE_FIELDS.items():
            observation = {field: None if i % 2 else i for i, field in enumerate(fields)}
            packed = encode_observation(channel, observation, True)
            self.assertTrue(packed.startswith("@1"))
            self.assertEqual(decode_observation(channel, packed), observation)
            self.assertEqual(decode_observation(channel, json.dumps(observation)), observation)
            observation["new_channel"] = 1
            self.assertFalse(encode_observation(channel, observation, True).startswith("@1"))
            self.assertEqual(decode_observation(channel, encode_observation(channel, observation, True)),
                             observation)
