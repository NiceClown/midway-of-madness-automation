"""Language, packaging and isolated launcher checks. No desktop input."""
from pathlib import Path
import json
import re
import tempfile
import tkinter as tk
import unittest
from unittest.mock import patch

import i18n
from augment_ui import AugmentPicker
from augments import Approval, catalogue
from guided import Click
from launch_options import defaults, filtered, catalog
from launcher import Launcher
from provision import seed_profiles


class LanguageTests(unittest.TestCase):
    def test_new_install_english_and_persistence(self):
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/"language.json"
            self.assertEqual(i18n.read_language(path), "en")
            i18n.save_language("ru", path)
            self.assertEqual(i18n.read_language(path), "ru")
            with self.assertRaises(ValueError):
                i18n.save_language("xx", path)
            self.assertEqual(i18n.read_language(path), "ru")

    def test_placeholder_parity(self):
        for en, ru in i18n.RU.items():
            self.assertEqual(re.findall(r"{[^}]*}", en), re.findall(r"{[^}]*}", ru), en)

    def test_catalog_is_english_without_altering_recognition_data(self):
        with patch.object(i18n, "language", "en"):
            for group in catalogue().values():
                for effect in group.values():
                    self.assertNotRegex(i18n.effect_title(effect) + i18n.effect_name(effect), r"[А-Яа-яЁё]")
                    self.assertTrue(i18n.effect_title(effect))
            before = catalogue()["Marci"]["unleash-13b4e552"]
            self.assertEqual(i18n.effect_title(before), "Duration · Strikes per fury")
        with patch.object(i18n, "language", "ru"):
            self.assertIs(before, catalogue()["Marci"][before.id])
            self.assertEqual(i18n.effect_title(before), before.title)

    def test_search_shortcuts(self):
        items = catalog()[0]
        self.assertEqual(filtered(items, query="midway"), filtered(items, "special"))
        self.assertEqual(len(filtered(items, query="antiques")), 25)

    def test_journal_language_independent_of_display(self):
        for language in ("ru","en"):
            with patch.object(i18n,"language",language):
                label = i18n.tr("Component") + i18n.tr(" / menu {}").format(2)
                self.assertEqual(i18n.journal_action(label,"en"), "Component / menu 2")
                self.assertEqual(i18n.journal_action(label,"ru"), "Компонент / меню 2")
                action = Click("YASHA / BLADE OF ALACRITY",100,300,"left",1030)
                self.assertEqual(i18n.journal_line(action,"en"), "  YASHA / BLADE OF ALACRITY for 1030")
                self.assertEqual(i18n.journal_line(action,"ru"), "  YASHA / BLADE OF ALACRITY за 1030")
                self.assertEqual(i18n.journal_action("Scroll / UNRELATED", "ru"), "Scroll / UNRELATED")

    def test_calibration_never_replaces_personal_files(self):
        with tempfile.TemporaryDirectory() as temp:
            base=Path(temp)
            (base/"calibration").mkdir()
            (base/"calibration/samples.json").write_text("{}")
            seed_profiles(base)
            (base/"local/samples.json").write_text('{"custom":true}')
            seed_profiles(base)
            self.assertTrue(json.loads((base/"local/samples.json").read_text())["custom"])

    def test_switch_with_uncommitted_item_never_starts_input(self):
        try:
            root=tk.Tk()
        except tk.TclError as exc:
            self.skipTest(str(exc))
        root.withdraw()
        with patch.object(i18n,"language","en"), patch("launcher.preferences",return_value=defaults()), \
                patch("launcher.read_pools",return_value={}), patch("launcher.subprocess.Popen") as start, \
                patch.object(i18n,"save_language") as save:
            ui=Launcher(root)
            self.assertEqual(root.title(),"Midway of Madness Automation")
            self.assertEqual(ui.preview.cget("text"),"Dry Run")
            self.assertEqual(ui.rapid.cget("text"), "Quick clicks")
            self.assertTrue(ui.values()["rapid"])
            self.assertEqual(ui.gpu.cget("text"),"GPU capture (DXGI)")
            self.assertTrue(ui.values()["gpu"])
            ui.vars["gpu"].set(False)
            ui.vars["rapid"].set(False)
            ui.vars["item"].set("Dae")
            ui.column.set(ui.columns[1])
            picker=AugmentPicker(root,ui.art,Approval("Marci"),lambda _:None)
            picker.query.set("Strikes per fury")
            self.assertEqual([e.id for e in picker.visible],["unleash-13b4e552"])
            picker.close()
            ui.language_var.set(i18n.LANGUAGES["ru"])
            ui.switch_language()
            save.assert_called_once_with("ru")
            language, draft=ui.next_language
            self.assertEqual((language,draft["column"],draft["item"]), ("ru",2,"Dae"))
            i18n.language=language
            root=tk.Tk()
            root.withdraw()
            try:
                ui=Launcher(root,draft)
                self.assertEqual(ui.preview.cget("text"),"Проверить")
                self.assertEqual(ui.values()["column"],2)
                self.assertEqual(ui.rapid.cget("text"), "Быстрые клики")
                self.assertFalse(ui.values()["rapid"])
                self.assertFalse(ui.values()["gpu"])
                self.assertEqual(ui.gpu.cget("text"),i18n.tr("GPU capture (DXGI)"))
                self.assertEqual(ui.vars["item"].get(),"Dae")
                start.assert_not_called()
                root.after_cancel(ui.poll_id)
            finally:
                root.destroy()
