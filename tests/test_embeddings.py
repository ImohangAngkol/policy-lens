"""Portable tests of the topic upgrade. No model download or Ollama process required."""
import contextlib
import io
import os
import unittest
from unittest.mock import patch

with contextlib.redirect_stdout(io.StringIO()):
    from backend import embeddings as enc, topics, main
from pydantic import ValidationError


def fixture():
    # Make two overlapping classifiers with different second choices.
    def head(bias, cut, dense=False):
        item = {"w":[0.,0.,0.], "b":bias, "cut":cut, "task":"privacy"}
        if dense:
            item["dense"] = [1.] + [0.] * (enc.WIDTH-1)
        return item

    def profile(hybrid):
        return {"router":head(2.,None),
                "heads":{"Data Retention":head(3.,.5,hybrid),
                         "Data Security":head(1.,None if hybrid else .5),
                         "User Choice/Control":head(1.,.5 if hybrid else None)}}
    model = {"version":topics.VERSION, "idf":[1,1,1], **profile(False),
             "clusters":[{"w":[0,0,0], "norm2":0, "enriched":["Data Retention","User Choice/Control"]}]}
    bundle = {"default":"hybrid","digest":"local","fallback":"lexical",
              "profiles":{"lexical":profile(False),"hybrid":profile(True)}}
    return (model, {"we":0, "keep":1, "data":2}), bundle


class Embeddings(unittest.TestCase):
    def setUp(self):
        env = patch.dict(os.environ, {"POLICY_LENS_TOPICS":"auto","POLICY_LENS_ML":"1"})
        env.start()
        self.addCleanup(env.stop)
        base, bundle = fixture()
        for item in (patch.object(topics, "load_model",return_value=base),
                     patch.object(topics, "load_upgrade",return_value=bundle),
                     patch.object(topics, "_retry_at", 0.)):
            item.start()
            self.addCleanup(item.stop)

    def test_averaging_and_position(self):
        first, second = [1.] + [0.]*(enc.WIDTH-1), [0.,1.] + [0.]*(enc.WIDTH-2)
        with patch.object(enc, "_call", return_value={"embeddings":[first,second,second]}) as call:
            vectors = enc.encode(["z"*(enc.WINDOW+2),"short"])
            self.assertAlmostEqual(vectors[0][0], 2**-.5)
            self.assertEqual(vectors[1], second)
            self.assertFalse(call.call_args.args[1]["truncate"])
            self.assertEqual(call.call_args.args[1]["model"], enc.TAG)

    def test_loopback_client_never_follows_redirects(self):
        with patch.object(enc.http.client, "HTTPConnection") as constructor:
            constructor.return_value.getresponse.return_value.status=302
            with self.assertRaises(ValueError):
                enc.digest()
            constructor.assert_called_once_with("127.0.0.1",11434,timeout=2)
            constructor.return_value.close.assert_called_once()

    def test_invalid_vectors_are_rejected(self):
        for v in ([1.,2.],[0.]*enc.WIDTH,[float("nan")]*enc.WIDTH):
            with self.assertRaises(ValueError):
                enc.unit(v)
        with patch.object(enc, "_call",return_value={"embeddings":[]}):
            with self.assertRaises(ValueError):
                enc.encode(["a"])

    def test_selective_means_intersection(self):
        with patch.object(topics, "local_vector", return_value=[1.] + [0.]*(enc.WIDTH-1)) as call:
            classic = topics.guidance("we keep data","classic")
            call.assert_not_called()
            hybrid = topics.guidance("we keep data")
            selected = topics.guidance("we keep data","selective")
            self.assertEqual(selected["topics"], ["retention periods"])
            self.assertEqual(selected["aligned"],selected["topics"])
            self.assertEqual(set(selected["topics"]),set(classic["topics"]) & set(hybrid["topics"]))
            self.assertEqual(hybrid["profile"],"hybrid")

    def test_missing_encoder_and_cooldown(self):
        with patch.object(enc,"digest",return_value="changed"), patch.object(enc,"encode") as call:
            with self.assertLogs("uvicorn.error",level="WARNING"):
                first = topics.guidance("we keep data")
            second = topics.guidance("we keep data","selective")
            call.assert_not_called()
            self.assertEqual(first["profile"],"lexical")
            self.assertTrue(first["fallback"])
            self.assertEqual(second["profile"],"classic")
            self.assertTrue(second["fallback"])

    def test_failure_does_not_disclose_policy_or_cancel_scan(self):
        with patch.object(enc, "digest",return_value="local"), patch.object(enc,"encode",side_effect=TimeoutError("xyz-private")):
            with self.assertLogs("uvicorn.error",level="WARNING") as logs:
                info = topics.guidance("we keep data xyz-private")
            self.assertTrue(info["enabled"] and info["fallback"])
            self.assertNotIn("xyz-private",str(logs.output))
            self.assertNotIn("xyz-private",str(info))

    def test_missing_optional_weights_preserve_original(self):
        with patch.object(topics, "load_upgrade", return_value=None), patch.object(enc, "digest") as call:
            result=topics.guidance("we keep data", "selective")
            self.assertEqual(result["profile"],"classic")
            self.assertTrue(result["fallback"])
            call.assert_not_called()

    def test_off_and_no_known_tokens_skip_encoder(self):
        with patch.object(enc, "digest") as call:
            self.assertEqual(topics.guidance("xx")["topics"], [])
            with patch.dict(os.environ, {"POLICY_LENS_ML":"0"}):
                self.assertFalse(topics.guidance("we keep data")["enabled"])
            call.assert_not_called()

    def test_only_valid_policies_reach_api(self):
        with self.assertRaises(ValidationError):
            main.Section(text="sample", topic_policy="injected words")
        with patch.object(main,"run_model",return_value={}) as run:
            main.analyze_policy(main.Section(text="sample",topic_policy="classic"))
            run.assert_called_once_with("sample","fast",topic_policy="classic")

    def test_malformed_upgrade_falls_back(self):
        with patch.object(topics,"load_upgrade",side_effect=OSError):
            with self.assertLogs("uvicorn.error",level="WARNING"):
                data=topics.guidance("we keep data")
            self.assertTrue(data["enabled"])
            self.assertTrue(data["fallback"])
            self.assertEqual(data["profile"],"classic")


if __name__ == "__main__":
    unittest.main()
