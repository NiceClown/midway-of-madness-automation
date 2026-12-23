"""No screen capture, mouse or game processes. Real OCR reads files only."""
import i18n
from contextlib import redirect_stderr
from io import StringIO
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import Mock, patch

import numpy as np

from augments import Approval, catalogue, effects_for, read_pools, save_pool
from augment_scan import accepted, read_offer, resolve, review
from column_roll import assemble, collect, near_target
from launch_options import catalog, command, defaults
from ocr import Stop
from shop import args_for


DURATION="unleash-13b4e552"
PULSE="unleash-4f51cb83"
RADIUS="specialdelivery-ecede14b"
GUN="gunslinger-fcccb375"
CALL="thecalling-a0847f33"
SHOT="deadshot-45ece7cb"


class PoolTest(unittest.TestCase):
    def test_catalogue_and_signatures(self):
        self.assertEqual(set(catalogue()),set(catalog()[1]))
        with patch("augment_scan.custom_labels",return_value={}):
            for hero,entries in catalogue().items():
                icons={(e.icon,e.badge) for e in entries.values()}
                self.assertEqual(len(icons),len(entries),hero)
                for ident,e in entries.items():
                    with self.subTest(hero=hero,variant=ident):
                        self.assertEqual(resolve(hero,e.ability,e.title),ident)
                        self.assertEqual(e.id,ident)
        self.assertIn("item-acorn",effects_for("Hoodwink"))
        self.assertNotIn("item-acorn",effects_for("Marci"))

    def test_pool_persists_per_hero_and_clear_is_local(self):
        with tempfile.TemporaryDirectory() as folder:
            p=Path(folder)/"test.json"
            a=Approval("Marci",(DURATION,PULSE),True,True)
            b=Approval("Muerta",(GUN,))
            self.assertEqual(read_pools(p),{})
            save_pool(a,p)
            save_pool(b,p)
            self.assertEqual(read_pools(p),{"Marci":a,"Muerta":b})
            save_pool(Approval("Marci"),p)
            self.assertEqual(read_pools(p),{"Muerta":b})
            p.write_text('{"Muerta":{"ids":["fake"]}}',encoding="utf8")
            with self.assertRaises(ValueError):
                read_pools(p)

    def test_invalid_flags_never_disable_filter_silently(self):
        for args in [("Muerta",(PULSE,)),("Marci",(DURATION,DURATION)),("Marci",(),True),
                     ("Marci",(),False,True),("Unknown",()),("Marci",(DURATION,),"false")]:
            with self.subTest(args=args),self.assertRaises(ValueError):
                Approval(*args)
        with self.assertRaises(ValueError):
            command(defaults(),approval=Approval("Marci",(DURATION,)))
        with redirect_stderr(StringIO()),self.assertRaises(SystemExit):
            args_for(command(defaults())[6:]+["--approve",PULSE])

    def test_launcher_command_roundtrip(self):
        v=dict(defaults(),hero="Marci",collect=True)
        pool=Approval("Marci",(DURATION,PULSE),True,True)
        dry=args_for(command(v,approval=pool)[6:])
        self.assertEqual((dry.approval,dry.mode,dry.via),(pool,"scan","Crystalys"))
        self.assertFalse("--confirm" in command(v,approval=pool))
        self.assertIsNone(args_for(command(v,approval=Approval("Marci"))[6:]).approval)
        self.assertEqual(args_for(command(v,live=True,approval=pool)[6:]).approval,pool)

    def test_any_only_and_no_bonus(self):
        rows=((1,DURATION),(2,RADIUS))
        any_one=Approval("Marci",(DURATION,))
        only_one=Approval("Marci",(DURATION,),True)
        self.assertTrue(accepted(rows,any_one))
        self.assertFalse(accepted(rows,only_one))
        self.assertTrue(accepted(rows,Approval("Marci",(RADIUS,DURATION),True)))
        self.assertFalse(accepted(((1,DURATION),(2,"curse")),only_one))
        self.assertFalse(accepted((),only_one))
        self.assertFalse(accepted((),any_one))
        self.assertTrue(accepted((),Approval("Marci")))

    def test_distinguishes_same_skill_and_requires_complete_stat_set(self):
        self.assertEqual(resolve("Marci","UNLEASH","Strikes за fury +2 Длительность +1"),DURATION)
        self.assertEqual(resolve("Marci","Unleash","Урон от импульса +6 Радиус импульса +8"),PULSE)
        for ability,stats in [("Unleash","Длительность"),("Rebound","Длительность Strikes за fury"),
                              ("Unleash","Длительность + Урон от импульса"),("Unleash",""),("","Damage")]:
            with self.assertRaises(Stop):
                resolve("Marci",ability,stats)


class OfferTest(unittest.TestCase):
    def view(self,via=False):
        cfg=dict(approval=Approval("Marci",(DURATION,),False,via),any_effect=True,
                 approved_via="Crystalys",target=dict(hero="Marci",item="Daedalus"),on_switch=Mock())
        return SimpleNamespace(cfg=cfg,cols=["left","middle","right"],ocr=Mock(),
                      names=("daedalus","crystalys","daedalus"),titles=("Daedalus","Crystalys","Daedalus"))

    def test_review_bound_to_column_and_cached_for_one_frame(self):
        g=self.view()
        with patch("augment_scan.read_offer",side_effect=[((2,PULSE),),((1,DURATION),)]) as read:
            self.assertEqual(near_target(g,"Crystalys"),("Daedalus",2))
            self.assertIsNone(review(g,0))
            self.assertEqual(review(g,2),((1,DURATION),))
            self.assertEqual([c.args[0] for c in read.call_args_list],["left","right"])

    def test_filter_opt_in_for_intermediate_and_no_work_for_unrelated_offer(self):
        g=self.view()
        g.names=("sword","crystalys","staff")
        with patch("augment_scan.read_offer",return_value=((2,PULSE),)) as read:
            self.assertEqual(near_target(g,"Crystalys"),("Crystalys",1))
            self.assertEqual(review(g,2),())
            read.assert_not_called()
            g.cfg["approval"]=Approval("Marci",(DURATION,),False,True)
            self.assertIsNone(near_target(g,"Crystalys"))
            read.assert_called_once_with("middle","Marci",g.ocr)

    def test_disabled_filter_and_penalty_veto(self):
        g=self.view()
        with patch("augment_scan.read_offer") as read:
            g.cfg["skip_negative"]=True
            with patch("penalties.penalty_rows",return_value=(1,)):
                self.assertIsNone(near_target(g,""))
            g.cfg.update(skip_negative=False,approval=None)
            self.assertEqual(near_target(g,""),("Daedalus",0))
            read.assert_not_called()

    def test_no_action_on_ambiguous_or_disallowed_card(self):
        g=self.view()
        with patch("augment_scan.read_offer",side_effect=Stop("закрыто")):
            with self.assertRaisesRegex(Stop,("Колонка 1" if i18n.language=="ru" else "Column 1")):
                near_target(g,"")
        with patch("augment_scan.read_offer",return_value=((1,PULSE),)):
            with self.assertRaisesRegex(Stop,("Примочки" if i18n.language=="ru" else "Augments")):
                next(assemble(g,0,"Daedalus",1000))
        g.cfg["target"]["hero"]="Muerta"
        with self.assertRaises(Stop):
            review(g,0)

    def test_mismatch_refunded_before_new_match_on_same_name(self):
        g=self.view()
        g.cfg.update(find_only=True,continuous=True)
        g.names=("daedalus","sword","staff")
        g.gold=10264
        g.samples=SimpleNamespace(icons={})
        def roll(view,*args):
            yield "temporary roll"
            yield "refund"
            clean=SimpleNamespace(**{k:v for k,v in vars(view).items() if k!="_augments"})
            return clean,dict(returned=view.gold,total=3000,candidate=True,
                              **{"from":"Daedalus","to":"Daedalus"})
        with patch("augment_scan.read_offer",side_effect=[((1,PULSE),),((1,DURATION),)]) as read, \
                patch("column_roll.transaction",roll),patch("column_roll.assemble") as buy:
            run=collect(g,0,2300,"",2)
            self.assertEqual(next(run),"temporary roll")
            self.assertEqual(next(run),"refund")
            read.assert_called_once()
            with self.assertRaises(StopIteration) as result:
                next(run)
            self.assertEqual(result.exception.value["found"],"Daedalus")
            self.assertEqual(read.call_count,2)
            buy.assert_not_called()

    def test_generic_item_russian_title_fallback(self):
        o=Mock()
        o.batch.side_effect=[{(1,0):"NPEA",(1,1):"npeameT"},
                             {(1,0):"Второй заряд",(1,1):"Второй заряд"},
                             {(1,0):"Предмет",(1,1):"Предмет"}]
        with patch("augment_scan.regions",return_value=[(1,np.zeros((205,330,3),np.uint8))]):
            self.assertEqual(read_offer(None,"Marci",o),((1,"item-charge"),))

    def test_disagreeing_passes_never_match(self):
        o=Mock()
        o.batch.side_effect=[{(1,0):"Unleash",(1,1):"Unleash"},
                             {(1,0):"Длительность Strikes за fury",(1,1):"Уровень способности"}]
        with patch("augment_scan.regions",return_value=[(1,np.zeros((205,330,3),np.uint8))]):
            with self.assertRaisesRegex(Stop,("Разные результаты" if i18n.language=="ru" else "The two readings disagree")):
                read_offer(None,"Marci",o)


class VisualTest(unittest.TestCase):
    def setUp(self):
        import tkinter as tk
        from gallery import Illustrations
        try:
            self.root=tk.Tk()
        except tk.TclError as err:
            self.skipTest(str(err))
        self.root.withdraw()
        self.addCleanup(self.root.destroy)
        self.art=Illustrations(self.root)

    def test_every_picture_decodes_with_launcher(self):
        images={pic for group in catalogue().values() for e in group.values()
                for pic in (e.icon,e.badge)}
        for name in images:
            photo=self.art.get(name,"abilities",(48,48))
            self.assertIsNotNone(photo,name)
            self.assertEqual((photo.width(),photo.height()),(48,48))

    def test_visual_selection_search_cancel_save_reset(self):
        from augment_ui import AugmentPicker
        callback=Mock()
        picker=AugmentPicker(self.root,self.art,Approval("Marci"),callback)
        picker.group("Unleash")
        picker.query.set("длитель")
        self.assertEqual([e.id for e in picker.visible],[DURATION])
        picker.query.set("strikes за fury")
        self.assertEqual([e.id for e in picker.visible],[DURATION])
        picker.toggle(0)
        picker.clear_query()
        picker.query.set("пульсац")
        picker.toggle(next(i for i,e in enumerate(picker.visible) if e.id==PULSE))
        picker.clear_query()
        picker.starred.set(True)
        picker.filter()
        self.assertEqual({e.id for e in picker.visible},{PULSE,DURATION})
        picker.only.set(True)
        picker.via.set(True)
        picker.save()
        chosen=callback.call_args.args[0]
        self.assertTrue(chosen.only and chosen.via)
        self.assertEqual(set(chosen.ids),{PULSE,DURATION})
        picker=AugmentPicker(self.root,self.art,chosen,callback)
        picker.reset()
        self.assertEqual(picker.selection(),Approval("Marci"))
        picker.close()
        callback.assert_called_once()

    def test_hero_switch_restores_selection_without_saving_launch_settings(self):
        from launcher import Launcher
        pool=Approval("Muerta",(GUN,))
        with patch("launcher.preferences",return_value=defaults()),patch("launcher.read_pools",return_value={}), \
                patch("launcher.save_pool") as save,patch("launcher.subprocess.Popen") as start:
            app=Launcher(self.root)
            app.set_effects(pool)
            app.vars["hero"].set("Marci")
            self.assertEqual(app.approval(),Approval("Marci"))
            app.vars["hero"].set("Muerta")
            self.assertEqual(app.approval(),pool)
            save.assert_called_once_with(pool)
            start.assert_not_called()
