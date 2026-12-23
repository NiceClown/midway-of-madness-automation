"""The real local artwork and hidden widgets only. No game input or network."""
import i18n
import unittest
from types import SimpleNamespace
from unittest.mock import patch
import tkinter as tk

from gallery import ItemGallery, Illustrations
from launch_options import (ALIASES, artwork, catalog, command, defaults, describe_item,
                            filtered, image_path, item_name, normal)
from launcher import Launcher


class CatalogTests(unittest.TestCase):
    def setUp(self):
        self.items,self.heroes=catalog()

    def test_manifest_has_every_item_and_portrait(self):
        self.assertEqual((len(self.items),len(self.heroes)),(128,31))
        self.assertEqual(set(self.items),set(artwork()["items"]))
        self.assertEqual(set(self.heroes),set(artwork()["heroes"]))
        self.assertEqual(len(set(map(normal,self.items))),len(self.items))
        self.assertTrue(set(ALIASES.values()).issubset(self.items))
        for names,folder in [(self.items,"items"),(self.heroes,"heroes")]:
            for name in names:
                self.assertTrue(image_path(name,folder).is_file(),name)
        self.assertIsNone(image_path("../other"))
        self.assertIsNone(image_path("Daedalus","../items"))

    def test_mode_groups_and_reference(self):
        special=filtered(self.items,"special")
        relics=filtered(self.items,query="реликвии")
        self.assertEqual(len(special),32)
        self.assertEqual(len(relics),25)
        self.assertTrue(set(relics).issubset(special))
        self.assertIn("Trident",relics)
        self.assertIn("Vambrace",special)
        self.assertIn("Quickening Charm",special)
        self.assertIn("Unwavering Condition",special)
        self.assertNotIn("Daedalus",special)
        self.assertEqual(len(filtered(self.items,"component")),11)
        self.assertEqual(len(filtered(self.items,"item")),85)
        for n in relics:
            row=artwork()["items"][n]
            self.assertTrue(row["recipe"])
            self.assertTrue(set(row["heroes"]).issubset(self.heroes))
        self.assertIn("Power Treads + Vambrace",describe_item("Treads of Ermacor","Muerta")[1])
        self.assertIn(("вне списка" if i18n.language=="ru" else "outside hero pool"),describe_item("Khanda","Muerta")[0])

    def test_queries_and_aliases(self):
        self.assertEqual(filtered(self.items,query="Dra")[0],"Dragon Lance")
        self.assertEqual(filtered(self.items,query="вАмбр"),["Vambrace"])
        self.assertEqual(filtered(self.items,query="бкб"),["Black King Bar"])
        self.assertEqual(filtered(self.items,"special","дАеД"),[])
        self.assertEqual(filtered(self.items,"special","force"),["Force Boots"])
        self.assertEqual(item_name("коллекционный предмет",self.items),"коллекционный предмет")
        self.assertEqual(item_name("PENTA EDGED SWORD",self.items),"Penta-Edged Sword")
        self.assertEqual(item_name("даед",self.items),"Daedalus")

    def test_new_target_reaches_worker_and_preserves_filter(self):
        values=dict(defaults(),item="Enchanted Quiver",via="",skip_negative=True)
        args=command(values)
        self.assertEqual(args[args.index("--item")+1],"Enchanted Quiver")
        self.assertIn("--skip-negative",args)
        self.assertIn("--dry-run",args)
        self.assertNotIn("--confirm",args)


class HiddenLauncherTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        try:
            cls.root=tk.Tk()
        except tk.TclError as exc:
            raise unittest.SkipTest("Graphical display unavailable") from exc
        cls.root.withdraw()
        with patch("launcher.preferences",return_value=defaults()):
            cls.ui=Launcher(cls.root)

    @classmethod
    def tearDownClass(cls):
        cls.root.destroy()

    def test_all_images_decode(self):
        art=self.ui.art
        for folder,size in (("items",(88,64)),("heroes",(64,36))):
            for name in artwork()[folder]:
                image=art.get(name,folder,size)
                self.assertIsNotNone(image,name)
                self.assertEqual((image.width(),image.height()),size)
                self.assertIs(image,art.get(name,folder,size))

    def test_missing_icon_still_selectable(self):
        art=Illustrations(self.root)
        with patch("gallery.image_path",return_value=None):
            art.preview(self.ui.picture,"Daedalus")
            self.assertTrue(self.ui.picture.cget("text"))
        self.ui.vars["item"].set("Daedalus")
        self.assertFalse(self.ui.picture.cget("text"))

    def test_choose_by_card_and_keyboard(self):
        ui=self.ui
        ui.vars["hero"].set("Lina")
        with patch("launcher.subprocess.Popen") as start:
            gallery=ItemGallery(self.root,ui.art,ui.items,"Lina","Ballista",ui.vars["item"].set)
            self.assertEqual(gallery.group,"special")
            self.assertEqual(gallery.matches[gallery.active],"Ballista")
            gallery.query.set("Pelt")
            self.assertEqual(gallery.index_at(SimpleNamespace(x=0,y=0)),-1)
            gallery.click(SimpleNamespace(x=70,y=35))
            self.assertEqual(ui.vars["item"].get(),"Pelt of the Old Wolf")
            gallery=ItemGallery(self.root,ui.art,ui.items,"Lina","",ui.vars["via"].set)
            gallery.query.set("колчан")
            gallery.choose(gallery.active)
            self.assertEqual(ui.vars["via"].get(),"Enchanted Quiver")
            self.assertEqual(ui.vars["item"].get(),"Pelt of the Old Wolf")
            start.assert_not_called()

    def test_inline_search_choose_clear_and_cancel(self):
        ui=self.ui
        ui.vars["hero"].set("Lina")
        quick=ui.search
        with patch.object(self.root,"focus_get",return_value=ui.item), \
                patch.object(quick.box,"winfo_width",return_value=340), \
                patch("launcher.subprocess.Popen") as start:
            ui.vars["item"].set("Force")
            self.assertTrue(quick.open)
            with patch("launcher.save") as save:
                ui.start(False)
                save.assert_not_called()
                start.assert_not_called()
            quick.step(1)
            quick.complete()
            self.assertEqual(ui.vars["item"].get(),"Force Staff")
            self.assertFalse(quick.open)
            ui.vars["item"].set("даед")
            quick.click(SimpleNamespace(y=18))
            self.assertEqual(ui.vars["item"].get(),"Daedalus")
            self.assertEqual(ui.vars["via"].get(),"Crystalys")
            quick.clear()
            self.assertEqual(len(quick.matches),len(ui.items))
            quick.wheel(SimpleNamespace(delta=-120,y=22))
            self.assertGreater(quick.first,0)
            quick.dismiss(None)
            self.assertFalse(quick.open)
            ui.vars["item"].set("New custom item")
            self.assertFalse(quick.open)
            self.assertEqual(ui.values()["item"],"New custom item")
            self.assertEqual(ui.live["state"],"disabled")
            start.assert_not_called()
