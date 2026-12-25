"""Offline tests for the Telegram command handlers.

Importing test_bot installs the telegram stub, writes a temp config and imports
bot, so these reuse that setup instead of repeating it. termux commands are
stubbed, so nothing touches a phone or the network.
"""
import asyncio
import types
import unittest
from unittest import mock

import test_bot  # noqa: F401  (sets up the stub package, config and bot module)

bot = test_bot.bot

AUTHORIZED = 42      # the allowed_users entry in test_bot's temp config
STRANGER = 7


class FakeMessage:
    def __init__(self):
        self.texts = []
        self.photos = 0

    async def reply_text(self, text, **kwargs):
        self.texts.append(text)

    async def reply_photo(self, photo, **kwargs):
        self.photos += 1


def make_update(user_id):
    return types.SimpleNamespace(
        effective_user=None if user_id is None else types.SimpleNamespace(id=user_id),
        message=FakeMessage(),
    )


def make_ctx(args=None):
    return types.SimpleNamespace(args=args or [])


def run(coro):
    return asyncio.run(coro)


class AuthGateTests(unittest.TestCase):
    def test_stranger_is_told_they_are_unauthorized(self):
        update = make_update(STRANGER)
        run(bot.h_start(update, make_ctx()))
        self.assertEqual(update.message.texts, ["Unauthorized"])

    def test_missing_user_is_rejected(self):
        update = make_update(None)
        run(bot.h_start(update, make_ctx()))
        self.assertEqual(update.message.texts, ["Unauthorized"])

    def test_other_commands_stay_silent_for_strangers(self):
        for handler in (bot.h_ping, bot.h_torch, bot.h_battery, bot.h_lock):
            update = make_update(STRANGER)
            with mock.patch.object(bot, "cmd") as cmd:
                run(handler(update, make_ctx()))
            self.assertEqual(update.message.texts, [], handler.__name__)
            cmd.assert_not_called()

    def test_authorized_start_lists_the_commands(self):
        update = make_update(AUTHORIZED)
        run(bot.h_start(update, make_ctx()))
        reply = update.message.texts[0]
        for command in ("/photo", "/torch", "/stream", "/ping"):
            self.assertIn(command, reply)
        self.assertIn("Web: http://", reply)


class CommandTests(unittest.TestCase):
    def setUp(self):
        self._torch = bot.TORCH_ON

    def tearDown(self):
        bot.TORCH_ON = self._torch

    def test_ping_replies_pong(self):
        update = make_update(AUTHORIZED)
        run(bot.h_ping(update, make_ctx()))
        self.assertEqual(update.message.texts, ["pong"])

    def test_torch_toggles_and_reports_the_state(self):
        bot.TORCH_ON = False
        with mock.patch.object(bot, "cmd") as cmd:
            first = make_update(AUTHORIZED)
            run(bot.h_torch(first, make_ctx()))
            second = make_update(AUTHORIZED)
            run(bot.h_torch(second, make_ctx()))
        self.assertTrue(first.message.texts[0].endswith("ON"))
        self.assertTrue(second.message.texts[0].endswith("OFF"))
        self.assertEqual(
            [call.args[0] for call in cmd.call_args_list],
            [["termux-torch", "on"], ["termux-torch", "off"]],
        )

    def test_speak_uses_the_words_after_the_command(self):
        update = make_update(AUTHORIZED)
        with mock.patch.object(bot, "cmd") as cmd:
            run(bot.h_speak(update, make_ctx(["hello", "there"])))
        cmd.assert_called_once_with(["termux-tts-speak", "hello there"])
        self.assertIn("hello there", update.message.texts[0])

    def test_speak_without_words_says_hello(self):
        update = make_update(AUTHORIZED)
        with mock.patch.object(bot, "cmd") as cmd:
            run(bot.h_speak(update, make_ctx([])))
        cmd.assert_called_once_with(["termux-tts-speak", "Hello"])

    def test_battery_reports_the_readings(self):
        update = make_update(AUTHORIZED)
        payload = '{"percentage": 87, "status": "CHARGING", "temperature": 31.5, "health": "GOOD"}'
        with mock.patch.object(bot, "cmd", return_value=payload):
            run(bot.h_battery(update, make_ctx()))
        reply = update.message.texts[0]
        self.assertIn("Level: 87%", reply)
        self.assertIn("Status: CHARGING", reply)

    def test_battery_failure_is_reported(self):
        update = make_update(AUTHORIZED)
        with mock.patch.object(bot, "cmd", return_value="not json"):
            run(bot.h_battery(update, make_ctx()))
        self.assertEqual(update.message.texts, ["❌ Could not read battery"])


if __name__ == "__main__":
    unittest.main()
