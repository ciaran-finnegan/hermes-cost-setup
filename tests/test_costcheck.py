"""Tests for costcheck: the redaction and the pure check logic. Run with:

    python3 -m unittest discover -s tests -v
"""
import importlib.util
import unittest
from pathlib import Path

_SCRIPT = Path(__file__).resolve().parents[1] / "skills" / "hermes-cost-setup" / "scripts" / "costcheck.py"
_spec = importlib.util.spec_from_file_location("costcheck", _SCRIPT)
cc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(cc)

HOMES = ["/Users/alexsmith", "/home/alexsmith", "C:\\Users\\alexsmith", "C:/Users/alexsmith"]
HOSTS = ["alexs-macbook"]


def scrub(text):
    return cc.scrub(text, homes=HOMES, hosts=HOSTS)


class ScrubTests(unittest.TestCase):
    def test_home_paths_become_tilde(self):
        self.assertEqual(scrub("/Users/alexsmith/.hermes/config.yaml"), "~/.hermes/config.yaml")
        self.assertEqual(scrub("/home/alexsmith/.hermes/plugins"), "~/.hermes/plugins")
        self.assertEqual(scrub("C:\\Users\\alexsmith\\.hermes"), "~\\.hermes")

    def test_other_peoples_home_paths_lose_the_user_name(self):
        self.assertEqual(scrub("/home/jordan/project/file.txt"), "/home/<user>/project/file.txt")
        self.assertEqual(scrub("/Users/jordan/Library"), "/Users/<user>/Library")
        self.assertEqual(scrub("D:\\Users\\jordan\\AppData"), "D:\\Users\\<user>\\AppData")

    def test_email_addresses(self):
        out = scrub("signed in as alex.smith+work@example.co.uk on the Max plan")
        self.assertNotIn("alex.smith", out)
        self.assertIn("<email>", out)

    def test_provider_keys_and_tokens(self):
        samples = [
            "sk-ant-api03-AbCdEfGh1234567890",
            "sk-proj-abcdefghijklmnop",
            "ghp_abcdefghijklmnopqrstuvwxyz0123456789",
            "github_pat_11ABCDEFG0abcdefghijklmnop",
            "xoxb-1234567890-abcdefghij",
            "AKIAIOSFODNN7EXAMPLE",
            "AIzaSyA1234567890abcdefghijklmnop",
            "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTYifQ.abc123def456",
        ]
        for sample in samples:
            out = scrub("value %s end" % sample)
            self.assertNotIn(sample, out, sample)
            self.assertIn("<redacted>", out, sample)

    def test_bearer_headers_and_key_value_pairs(self):
        self.assertNotIn("abc123secretvalue", scrub("Authorization: Bearer abc123secretvalue"))
        self.assertEqual(scrub("OPENAI_API_KEY=hunter2hunter2"), "OPENAI_API_KEY=<redacted>")
        self.assertEqual(scrub('password: "correct horse"'), "password: <redacted>")
        self.assertNotIn("s3cr3t", scrub("api_key = s3cr3t"))

    def test_urls_with_credentials(self):
        out = scrub("https://alex:pa55word@proxy.example.com:8080/v1")
        self.assertNotIn("pa55word", out)
        self.assertNotIn("alex:", out)

    def test_ip_addresses_uuids_and_hostnames(self):
        self.assertEqual(scrub("connect to 192.168.1.44 failed"), "connect to <ip> failed")
        self.assertEqual(scrub("listening on 127.0.0.1"), "listening on 127.0.0.1")
        self.assertEqual(scrub("org 3f2504e0-4f89-11d3-9a0c-0305e82c3301"), "org <id>")
        self.assertEqual(scrub("host alexs-macbook is up"), "host <host> is up")

    def test_long_mixed_tokens_go_but_ordinary_text_stays(self):
        self.assertIn("<redacted>", scrub("token 9f86d081884c7d659a2feaa0c55ad015a3bf4f1b2b0b822cd15d6c15b0f00a08"))
        text = "Claude Code (subscription) needs the `claude` command, and Hermes can't find it."
        self.assertEqual(scrub(text), text)
        version = "Hermes Agent vgit.48e11bb (2026.9.24) · stable · local 48e11bbb61be"
        self.assertEqual(scrub(version), version)

    def test_provider_and_model_names_survive(self):
        text = "sonnet on claude-subscription-directsdk-experimental; fallback anthropic/claude-sonnet-5.5 on openrouter"
        self.assertEqual(scrub(text), text)

    def test_public_name(self):
        self.assertEqual(cc.public_name("claude-sonnet-5-5"), "claude-sonnet-5-5")
        self.assertEqual(cc.public_name("opus[1m]"), "opus[1m]")
        self.assertEqual(cc.public_name(None), "(not set)")
        self.assertEqual(cc.public_name("my server at home!"), "(hidden: unusual name)")


class ParseTests(unittest.TestCase):
    def test_parse_json_output(self):
        self.assertEqual(cc.parse_json_output('{"provider": "x", "default": "sonnet"}'), {"provider": "x", "default": "sonnet"})
        self.assertEqual(cc.parse_json_output("a warning line\n[]"), [])
        self.assertIsNone(cc.parse_json_output("null"))
        self.assertEqual(cc.parse_json_output('"stop"'), "stop")
        self.assertEqual(cc.parse_json_output("60"), 60)
        self.assertIsNone(cc.parse_json_output("Config key not set: agent.reasoning_effort"))

    def test_parse_version(self):
        self.assertEqual(cc.parse_version("2.1.347 (Claude Code)"), (2, 1, 347))
        self.assertIsNone(cc.parse_version("no version here"))

    def test_version_line_skips_warnings(self):
        text = "Could not resolve the stable source release: HTTP Error 403\nHermes Agent v1.2.3 · stable\nInstall directory: /x"
        self.assertEqual(cc.version_line(text), "Hermes Agent v1.2.3 · stable")
        self.assertEqual(cc.version_line("something else"), "something else")
        self.assertEqual(cc.version_line(""), "")

    def test_parse_cost_status(self):
        limited = "Today (2026-12-15) — $0.0000 of $5.00 (fleet) this profile · fleet total $0.0000\n[....] 0%"
        unlimited = "Today (2026-12-15) — $0.0000 this profile · fleet total $0.0000\nlimit: unlimited"
        self.assertEqual(cc.parse_cost_status(limited), ("limit", True))
        self.assertEqual(cc.parse_cost_status(unlimited), ("unlimited", False))
        self.assertEqual(cc.parse_cost_status("Unknown command `/cost`."), ("unknown", False))
        self.assertEqual(cc.parse_cost_status(""), ("unknown", False))


def _facts(**overrides):
    """Facts for a finished setup; tests override single items."""
    aux = {name: {"provider": cc.PROVIDER, "model": "haiku"} for name in ("compression", "title_generation", "approval")}
    aux.update({"vision": {"provider": "auto", "model": ""}, "moa_reference": {"provider": "auto", "model": ""},
                "transient_retries": 2, "free_only": False})
    facts = {
        "hermes": "/usr/bin/hermes", "hermes_version_line": "Hermes Agent v1", "backup_found": True,
        "provider_plugin_installed": True, "claude": "/usr/bin/claude", "claude_version": (2, 1, 347),
        "claude_logged_in": True, "extra_usage": "stop", "extra_usage_reserve_percent": 95,
        "model": {"provider": cc.PROVIDER, "default": "sonnet"}, "auxiliary": aux, "fallback": [],
        "plugins_enabled": ["cost-sentinel"], "budget_plugin_installed": True, "cost_state": "limit",
        "max_turns": 60,
    }
    facts.update(overrides)
    return facts


def _status(checks, ident):
    return next(check["status"] for check in checks if check["id"] == ident)


class EvaluateTests(unittest.TestCase):
    def test_finished_setup_has_nothing_outstanding(self):
        checks = cc.evaluate(_facts())
        self.assertTrue(all(check["status"] == cc.OK for check in checks), checks)
        self.assertIn("Nothing outstanding", cc.next_step(checks))

    def test_missing_hermes_stops_early(self):
        checks = cc.evaluate({"hermes": None})
        self.assertEqual([check["status"] for check in checks], [cc.FAIL])

    def test_fresh_install_points_at_the_backup_first(self):
        checks = cc.evaluate({"hermes": "/usr/bin/hermes", "model": {"provider": "anthropic", "default": "claude-opus-5-5"},
                              "auxiliary": {"compression": {"provider": "auto", "model": ""}}, "fallback": []})
        self.assertEqual(_status(checks, "backup"), cc.TODO)
        self.assertEqual(_status(checks, "plugin"), cc.TODO)
        self.assertEqual(_status(checks, "claude_cli"), cc.TODO)
        self.assertEqual(_status(checks, "main_model"), cc.TODO)
        self.assertIn("Step 1", cc.next_step(checks))

    def test_signed_out_cli(self):
        checks = cc.evaluate(_facts(claude_logged_in=False))
        self.assertEqual(_status(checks, "claude_login"), cc.TODO)

    def test_old_cli_is_a_warning(self):
        checks = cc.evaluate(_facts(claude_version=(2, 1, 200)))
        self.assertEqual(_status(checks, "claude_cli"), cc.WARN)

    def test_premium_default_is_a_warning(self):
        checks = cc.evaluate(_facts(model={"provider": cc.PROVIDER, "default": "opus"}))
        self.assertEqual(_status(checks, "main_model"), cc.WARN)

    def test_overage_setting(self):
        self.assertEqual(_status(cc.evaluate(_facts(extra_usage="notify")), "overage"), cc.TODO)
        self.assertEqual(_status(cc.evaluate(_facts(extra_usage=None)), "overage"), cc.TODO)
        self.assertEqual(_status(cc.evaluate(_facts(extra_usage_reserve_percent=None)), "overage"), cc.TODO)

    def test_auxiliary_buckets(self):
        aux = {"compression": {"provider": "auto", "model": ""}, "vision": {"provider": "auto", "model": ""}}
        self.assertEqual(_status(cc.evaluate(_facts(auxiliary=aux)), "auxiliary"), cc.TODO)
        aux = {"compression": {"provider": "openrouter", "model": "google/gemini-flash"}}
        self.assertEqual(_status(cc.evaluate(_facts(auxiliary=aux)), "auxiliary"), cc.WARN)
        aux = {"compression": {"provider": cc.PROVIDER, "model": "opus"}}
        self.assertEqual(_status(cc.evaluate(_facts(auxiliary=aux)), "auxiliary"), cc.WARN)

    def test_vision_and_moa_slots_are_left_alone(self):
        aux = {"compression": {"provider": cc.PROVIDER, "model": "haiku"},
               "vision": {"provider": "auto", "model": ""}, "moa_aggregator": {"provider": "auto", "model": ""}}
        self.assertEqual(_status(cc.evaluate(_facts(auxiliary=aux)), "auxiliary"), cc.OK)

    def test_fallback_chain(self):
        premium = [{"provider": "anthropic", "model": "claude-opus-5-5"}]
        self.assertEqual(_status(cc.evaluate(_facts(fallback=premium)), "fallback"), cc.WARN)
        cheap = [{"provider": "openrouter", "model": "google/gemini-flash"}]
        self.assertEqual(_status(cc.evaluate(_facts(fallback=cheap)), "fallback"), cc.INFO)

    def test_budget_states(self):
        self.assertEqual(_status(cc.evaluate(_facts(cost_state="unlimited")), "budget"), cc.TODO)
        self.assertEqual(_status(cc.evaluate(_facts(plugins_enabled=[])), "budget"), cc.TODO)
        self.assertEqual(_status(cc.evaluate(_facts(plugins_enabled=[], budget_plugin_installed=False)), "budget"), cc.TODO)
        self.assertEqual(_status(cc.evaluate(_facts(cost_state="skipped")), "budget"), cc.INFO)


class ReportTests(unittest.TestCase):
    def test_report_scrubs_notes_and_contains_no_paths(self):
        facts = _facts(hermes_version_line="Hermes Agent v1", hermes_auth_status_line="signed in as someone@example.com")
        report = cc.render_report(facts, cc.evaluate(facts), notes="It failed for bob@example.com with key sk-abcdefgh12345678")
        self.assertNotIn("example.com", report)
        self.assertNotIn("sk-abcdefgh12345678", report)
        self.assertIn("### Checks", report)

    def test_issue_url_is_bounded_and_encoded(self):
        url = cc.issue_url("Step 4 failed: test turn", "x" * 20000)
        self.assertTrue(url.startswith("https://github.com/%s/issues/new?" % cc.REPO))
        self.assertLess(len(url), 8000)
        self.assertNotIn(" ", url)


if __name__ == "__main__":
    unittest.main()
