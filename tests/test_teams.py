import os
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from afgooien.engine import GameError  # noqa: E402
from afgooien.server import App  # noqa: E402

WEB = Path(__file__).resolve().parent.parent / "web"


def app_in(d: Path) -> App:
    return App(WEB, d / "s.json", d / "h.json", None, d / "spelers.json", d)


def turn(app, darts):
    for n, m in darts:
        app.command({"type": "dart", "number": n, "multiplier": m})
    return app.command({"type": "next"})


class TeamTests(unittest.TestCase):
    def test_members_rotate_and_undo(self):
        with tempfile.TemporaryDirectory() as d:
            app = app_in(Path(d))
            st = app.command({"type": "new_game", "mode": "x01", "settings": {"start": 301}, "teams": [
                {"name": "Rood", "members": [{"name": "Eloy"}, {"name": "Sanne"}]},
                {"name": "Blauw", "members": [{"name": "Kim"}, {"name": "Jan"}]}]})
            self.assertEqual([p["name"] for p in st["players"]], ["Rood", "Blauw"])
            seen = [st["team_cur"]["name"]]
            for _ in range(4):
                st = turn(app, [(1, 1)] * 3)
                seen.append(st["team_cur"]["name"])
            self.assertEqual(seen, ["Eloy", "Kim", "Sanne", "Jan", "Eloy"])
            self.assertEqual([t["cur"] for t in st["teams"]], [0, 1])
            st = app.command({"type": "undo"})            # terug in de beurt van Jan
            self.assertEqual(st["team_cur"]["name"], "Jan")
            # opgeslagen en weer geladen: zelfde rotatie
            st = app_in(Path(d)).state()
            self.assertEqual(st["team_cur"]["name"], "Jan")
            self.assertEqual(set(p["name"] for p in app.players.players), {"Eloy", "Sanne", "Kim", "Jan"})

    def test_bot_member_plays_and_history_has_teams(self):
        with tempfile.TemporaryDirectory() as d:
            app = app_in(Path(d))
            app.command({"type": "new_game", "mode": "x01", "settings": {"start": 101}, "teams": [
                {"name": "Mensen", "members": [{"name": "Eloy"}]},
                {"name": "Bots", "members": [{"name": "Bot 3", "bot": 3}, {"name": "Bot 5", "bot": 5}]}]})
            self.assertFalse(app._current_is_bot())
            st = turn(app, [(20, 1)] * 3)
            self.assertEqual(st["team_cur"], {"name": "Bot 3", "bot": 3})
            self.assertTrue(app._current_is_bot())
            self.assertIsNotNone(app._bot_timer)           # de bot gaat gooien
            app._bot_timer.cancel()
            # Eloy wint het potje: in de geschiedenis staan de teams
            with app.lock:
                app.game.throw({"number": 20, "multiplier": 1})
                app.game.next_player()
                app._changed()
            app._bot_timer and app._bot_timer.cancel()
            st = app.state()
            self.assertEqual(st["team_cur"]["name"], "Eloy")
            for n, m in ((20, 3), (1, 1)):
                app.command({"type": "dart", "number": n, "multiplier": m})
            st = app.command({"type": "dart", "number": 0, "multiplier": 0})   # 101-60-20... nog niet uit
            app.command({"type": "next"})
            g = None
            with app.lock:
                app.game.events = app.game.events[:1]
                app.game._rebuild()
                app.game.throw({"number": 20, "multiplier": 3})
                app.game.throw({"number": 1, "multiplier": 1})
                app.game.throw({"number": 20, "multiplier": 2})
                app._changed()
                g = app.history.games[-1]
            self.assertEqual(g["winner"], "Mensen")
            self.assertEqual(g["teams"][1], {"name": "Bots", "members": ["Bot 3", "Bot 5"], "bots": [3, 5]})
            app._bot_timer and app._bot_timer.cancel()
            app.command({"type": "player_rename", "name": "Eloy", "new_name": "Eloy V"})
            self.assertEqual(app.history.games[-1]["teams"][0]["members"], ["Eloy V"])

    def test_validation(self):
        with tempfile.TemporaryDirectory() as d:
            app = app_in(Path(d))
            bad = [
                [{"name": "A", "members": [{"name": "Eloy"}]}],                                   # maar 1 team
                [{"name": "A", "members": [{"name": "Eloy"}]}, {"name": "B", "members": [{"name": "eloy"}]}],
                [{"name": "A", "members": [{"name": "Eloy"}]}, {"name": "a", "members": [{"name": "Kim"}]}],
                [{"name": "A", "members": [{"name": "Eloy"}]}, {"name": "B", "members": []}],
            ]
            for teams in bad:
                with self.subTest(teams=teams), self.assertRaises(GameError):
                    app.command({"type": "new_game", "mode": "afgooien", "teams": teams})
            st = app.command({"type": "new_game", "mode": "afgooien", "teams": [
                {"name": "", "members": [{"name": "Eloy"}, {"name": "Sanne"}]}, {"name": "", "members": [{"name": "Kim"}]}],
                "settings": {"numbers": "random", "target": 10}})
            self.assertEqual([p["name"] for p in st["players"]], ["Team 1", "Team 2"])
            nums = [p["number"] for p in st["players"]]
            self.assertTrue(all(1 <= n <= 20 for n in nums) and len(set(nums)) == 2)
            self.assertEqual(st["sel_step"], "bull")       # geloot: meteen naar de bull
            self.assertNotEqual(app.game.settings.seed, 0)
            st = app.command({"type": "reset"})
            self.assertIsNone(st["teams"])


if __name__ == "__main__":
    unittest.main()
