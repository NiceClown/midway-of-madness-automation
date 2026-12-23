"""Local pool snapshots, hidden widgets and dry screenshots. Never start a live worker."""
import io
import json
import tempfile
import tkinter as tk
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from gallery import ItemGallery
from launcher import Launcher
from launch_options import (artwork, catalog, command, compatible, defaults, filtered,
                            hero_items, pools, preferences, save, validated)
from shop import args_for


class HeroPools(unittest.TestCase):
    def test_every_hero_and_recipe(self):
        items,heroes=catalog()
        self.assertEqual(set(heroes),set(pools()))
        self.assertEqual(len(heroes),31)
        combined=set()
        for hero in heroes:
            pool=hero_items(hero)
            direct=pools()[hero]
            self.assertEqual(len(pool),len(set(pool)))
            self.assertGreater(len(pool),30)
            self.assertTrue(set(pool)<=set(items))
            self.assertTrue(set(direct["items"]+direct["relics"])<=set(pool))
            expected={n for n,r in artwork()["items"].items() if hero in r.get("heroes",[])}
            self.assertEqual(set(direct["relics"]),expected)
            for item in set(pool)-set(direct["items"])-expected:
                self.assertEqual(artwork()["items"][item]["kind"],"relic_part")
                self.assertTrue(any(item in artwork()["items"][n]["recipe"] for n in expected))
            if "Daedalus" in pool:
                self.assertIn("Crystalys",pool)
            self.assertNotIn("Unwavering Condition",pool)
            combined.update(pool)
        self.assertEqual(len(combined),122)

    def test_pool_boundaries(self):
        self.assertEqual(len(hero_items("Muerta")),59)
        self.assertIn("Enchanted Quiver",hero_items("Muerta"))
        self.assertNotIn("Enchanted Quiver",hero_items("Axe"))
        self.assertNotIn("Daedalus",hero_items("Axe"))
        self.assertNotIn("Vanguard",hero_items("Muerta"))
        self.assertIn("Vanguard",hero_items("Marci"))
        self.assertIn("Crimson Guard",hero_items("Bex & Bogg"))
        self.assertNotIn("Minotaur Horn",hero_items("Bex & Bogg"))
        self.assertEqual(filtered(hero_items("Axe"),query="даед"),[])
        self.assertEqual(filtered(hero_items("Muerta"),query="даед"),["Daedalus"])

    def test_no_fallback_when_data_missing(self):
        self.assertEqual(hero_items("missing"),[])
        with patch("launch_options.pools",return_value={}):
            self.assertEqual(hero_items("Muerta"),[])
            with self.assertRaises(ValueError):
                command(defaults())
        with patch("launch_options.artwork",return_value={"items":{},"heroes":{}}):
            self.assertEqual(hero_items("Muerta"),[])

    def test_command_and_parser_guard(self):
        args=command(defaults())
        self.assertTrue(args_for(args[6:]).manual_hero)
        for item in ("Daedalus","дАеД","New custom item","Dae_dal.us"):
            with self.assertRaises(ValueError):
                validated(dict(defaults(),hero="Axe",item=item,via=""))
        for via in ("Vanguard","авангард"):
            with self.assertRaises(ValueError):
                command(dict(defaults(),hero="Muerta",via=via,collect=True))
        args[args.index("--hero")+1]="Axe"
        with redirect_stderr(io.StringIO()),self.assertRaises(SystemExit):
            args_for(args[6:])

    def test_old_settings_keep_hero_and_limits_not_obsolete_selection(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"preferences.json"
            old=dict(defaults(),hero="Axe",reserve=4321,skip_negative=False)
            path.write_text(json.dumps(old),encoding="utf8")
            safe=preferences(path)
            self.assertEqual((safe["hero"],safe["item"],safe["via"]),("Axe","",""))
            self.assertEqual((safe["reserve"],safe["skip_negative"]),(4321,False))
            save(safe,path,allow_empty=True)
            self.assertEqual(preferences(path),safe)
            with self.assertRaises(ValueError):
                command(safe)
        self.assertEqual(compatible(dict(defaults(),via="Vanguard"))["via"],"")


class HeroChoice(unittest.TestCase):
    def test_switch_in_launcher(self):
        try:
            root=tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Graphical display unavailable") from exc
        root.withdraw()
        try:
            with patch("launcher.preferences",return_value=defaults()),patch("launcher.subprocess.Popen") as run:
                ui=Launcher(root)
                self.assertIn("Daedalus",ui.items)
                self.assertEqual(str(ui.via["state"]),"readonly")
                ui.vars["hero"].set("Axe")
                self.assertEqual(ui.vars["item"].get(),"")
                self.assertEqual(ui.vars["via"].get(),"")
                self.assertEqual(ui.live["state"],"disabled")
                self.assertNotIn("Crystalys",ui.via.cget("values"))
                ui.vars["item"].set("даед")
                self.assertFalse(ui.search.matches)
                self.assertEqual(ui.preview["state"],"disabled")
                self.assertEqual(ui.live["state"],"disabled")
                dialog=ItemGallery(root,ui.art,ui.all_items,"Axe","Daedalus",ui.vars["item"].set)
                self.assertEqual(set(dialog.items),set(ui.items))
                dialog.query.set("Daedalus")
                self.assertEqual(dialog.matches,[])
                dialog.close()
                ui.vars["item"].set("Vanguard")
                self.assertEqual(ui.live["state"],"normal")
                ui.vars["hero"].set("Marci")
                self.assertEqual(ui.vars["item"].get(),"Vanguard")
                ui.vars["hero"].set("Muerta")
                self.assertFalse(ui.vars["item"].get())
                ui.vars["item"].set("Daedalus")
                self.assertEqual(ui.vars["via"].get(),"Crystalys")
                self.assertEqual(ui.live["state"],"normal")
                ui.vars["via"].set("Vanguard")
                self.assertEqual(ui.live["state"],"disabled")
                run.assert_not_called()
        finally:
            root.destroy()
