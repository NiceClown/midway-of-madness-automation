"""Offline protocol tests, no desktop imports or operating-system input."""
import i18n
from dataclasses import replace
from pathlib import Path
import json
import unittest
from unittest.mock import Mock

from engine import Card, Offer, State, exact_labels, find_target, key, plan, run, validate
from ocr import ROOT, Stop


def config():
    cfg=json.loads((ROOT/"settings.json").read_text(encoding="utf8"))
    cfg["choices"]=json.loads((ROOT/"choices.json").read_text(encoding="utf8"))
    cfg["target"]={"hero":"Marci","item":"Daedalus","ability":"Unleash",
                   "effect":"Длительность & Strikes за fury","labels":["Длительность","Ударов в комбинации ярости"]}
    cfg["limits"].update(max_rolls=1,max_gross=5000,max_per_roll=2000,reserve=300,sale_seconds=8)
    return cfg


def augmented(name="Shawl", effect="Ударов в комбинации ярости: +1 Длительность: +1"):
    return Card(name,700,True,"Unleash",effect)


OTHER=Offer("Butterfly",(augmented("Talisman","Урон от пульсации: +50 Радиус пульсации: +50"),))
SIDE=Offer("Pipe of Insight",(augmented(),))
FOUND=Offer("Daedalus",(augmented("Crystalys"),))
START=Offer("Phase Boots",(Card("Boots of Speed",500,False,owned=True),
                           Card("Blades of Attack",700,True), Card("Chainmail",750,True)),1450)
NEXT=Offer("Perseverance",(Card("Ring of Health",950,True),Card("Void Stone",950,True)),1900)


def start(o=START):
    return State("Marci",3164,("bootsofspeed","","","","",""),(SIDE,o,OTHER),(1,))


def put(s,i,label,delta=0):
    slots=list(s.slots)
    slots[i]=label
    return replace(s,slots=tuple(slots),gold=s.gold+delta)


def cycle(s,replacement):
    parts=[c for c in s.offers[1].cards if not c.owned]
    a,b,r=[i for i,v in enumerate(s.slots) if not v][:3]
    first=put(s,a,key(parts[0].name),-parts[0].price)
    locked=put(first,a,"locked:"+key(parts[0].name))
    second=put(locked,b,key(parts[1].name),-parts[1].price)
    after=put(second,r,"recipe:"+key(s.offers[1].item))
    after=replace(after,offers=(SIDE,replacement,OTHER))
    sale=put(after,a,"",parts[0].price)
    end=put(sale,b,"",parts[1].price)
    return [first,locked,second,after,sale,end]


class Fake:
    def __init__(self,frames):
        self.frames=iter(frames)
        self.actions=[]
        self.notify=Mock()
        self.check=Mock()
        self.preflight=Mock()

    def observe(self,full=True):
        return next(self.frames)

    def act(self,action):
        self.actions.append(action)


def play(p,cfg,**kw):
    return run(p,cfg,live=True,log=lambda *_:None,**kw)


class EngineTests(unittest.TestCase):
    def setUp(self):
        self.cfg=config()
        self.s=start()
        self.frames=[self.s]+cycle(self.s,NEXT)

    def test_phase_example(self):
        p=Fake(self.frames)
        play(p,self.cfg)
        self.assertEqual([a.kind for a in p.actions],["buy","lock","buy","recipe","sell","sell"])
        self.assertEqual([a.slot for a in p.actions if a.kind in ("lock","sell")],[1,1,2])
        self.assertEqual([a.price for a in p.actions],[700,0,750,0,700,750])
        self.assertEqual(self.frames[-1].gold,3164)
        self.assertEqual(self.frames[-1].slots,("bootsofspeed","","","recipe:phaseboots","",""))

    def test_two_distinct_rolls_then_match_no_sales(self):
        self.cfg["limits"]["max_rolls"]=5
        p=Fake(self.frames+cycle(self.frames[-1],FOUND))
        msg=play(p,self.cfg)
        self.assertIn(("НАЙДЕНО" if i18n.language=="ru" else "FOUND"),msg)
        self.assertIn(("до продажи" if i18n.language=="ru" else "before sale"),msg)
        p.notify.assert_called_once()
        self.assertEqual([a.item for a in p.actions if a.kind=="recipe"],["Phase Boots","Perseverance"])
        self.assertEqual(len(p.actions),10)
        self.assertEqual(p.actions[-1].kind,"recipe")

    def test_unlisted_item_in_third_column(self):
        third=Offer("Not in the catalog",(Card("Alpha",200,True),Card("Bravo",90,True)),290)
        s=replace(self.s,offers=(SIDE,START,third),eligible=(1,2))
        self.assertEqual(plan(s,self.cfg,0)[0],2)

    def test_any_effect_only_matches_the_column_title(self):
        self.cfg["any_effect"]=True
        self.assertIsNone(find_target(start(Offer("Unrelated",(Card("Daedalus",900,True),))),self.cfg))
        p=Fake([start(Offer("DAEDALUS",(Card("Demon Edge",2200,True),),5500))])
        self.assertIn(("DAEDALUS за 5500" if i18n.language=="ru" else "DAEDALUS for 5500"),play(p,self.cfg))
        self.assertFalse(p.actions)

    def test_target_first_no_action(self):
        p=Fake([start(FOUND)])
        self.assertIn(("колонка 2" if i18n.language=="ru" else "column 2"),play(p,self.cfg))
        self.assertFalse(p.actions)
        p.preflight.assert_not_called()

    def test_dry_run_has_no_input(self):
        p=Fake(self.frames)
        self.assertIn(("Сухой" if i18n.language=="ru" else "Dry run"),run(p,self.cfg,log=lambda *_:None))
        self.assertFalse(p.actions)
        p.preflight.assert_not_called()

    def test_different_variant_and_neighbour(self):
        s=start(replace(OTHER,item="Daedalus"))
        self.assertIsNone(find_target(s,self.cfg))
        self.assertIsNone(find_target(start(),self.cfg))

    def test_other_hero_and_labels_configurable(self):
        self.cfg["target"]={"hero":"Lina","item":"Butterfly","ability":"Laguna Blade",
                            "effect":"Урон","labels":["Урон"]}
        s=replace(self.s,hero="LINA",offers=(SIDE,START,Offer("Butterfly",(
            Card("Eaglesong",2800,False,"LAGUNA BLADE","Урон: +80"),))))
        self.assertEqual(find_target(s,self.cfg)[0],2)

    def test_no_combination_across_cards(self):
        o=Offer("Daedalus",(augmented(effect="Длительность: +2"),augmented(effect="Ударов в комбинации ярости: +2")))
        with self.assertRaises(Stop):
            find_target(start(o),self.cfg)

    def test_label_order_and_aliases(self):
        self.assertTrue(exact_labels("Дальность +55 ;  Урон: + 4",["Урон|Ущерб","Дальность"]))
        self.assertFalse(exact_labels("Длительность оглушения +1",["Длительность"]))

    def test_wrong_hero_and_missing_card(self):
        for s in (replace(self.s,hero="Axe"),start(Offer("Daedalus",())),
                  start(Offer("Daedalus",(replace(augmented(),description=""),)))):
            p=Fake([s])
            with self.assertRaises(Stop): play(p,self.cfg)
            self.assertFalse(p.actions)

    def test_preflight_failure(self):
        p=Fake(self.frames)
        p.preflight.side_effect=Stop("нет образца")
        with self.assertRaises(Stop): play(p,self.cfg)
        self.assertFalse(p.actions)

    def test_bad_preconditions(self):
        unavailable=replace(START,cards=(Card("X",300,False),Card("Y",400,True)))
        for s in (replace(self.s,gold=1500),replace(self.s,eligible=()),
                  replace(self.s,slots=("b","c","d","e","","")),
                  replace(self.s,slots=("?","","","","","")),start(unavailable),
                  start(Offer("One",(Card("A",100,True),)))):
            p=Fake([s])
            with self.assertRaises(Stop): play(p,self.cfg)
            self.assertFalse(p.actions)

    def test_bad_transitions_are_never_retried(self):
        for index,change in [
            (1,lambda s:put(s,0,"")),                       # missing original boots
            (1,lambda s:put(s,1,"unexpected")),
            (2,lambda s:put(s,1,"bladesofattack")),          # no lock
            (3,lambda s:put(s,1,"")),                       # unexpected automatic assembly
            (4,lambda s:replace(s,gold=s.gold-1)),           # unexpected recipe cost
            (4,lambda s:replace(s,offers=(NEXT,START,OTHER))),
            (4,lambda s:replace(s,offers=self.s.offers)),
            (5,lambda s:replace(s,gold=s.gold-350)),         # partial refund
            (6,lambda s:replace(s,gold=3163)),
        ]:
            with self.subTest(index=index):
                frames=self.frames.copy()
                frames[index]=change(frames[index])
                p=Fake(frames)
                with self.assertRaises(Stop): play(p,self.cfg)
                self.assertEqual(len(p.actions),index)

    def test_gross_is_not_refilled(self):
        self.cfg["limits"].update(max_rolls=2,max_gross=3200)
        p=Fake(self.frames)
        with self.assertRaisesRegex(Stop,("бюджет" if i18n.language=="ru" else "budget")): play(p,self.cfg)
        self.assertEqual(len(p.actions),6)

    def test_emergency_stop_and_timeout(self):
        p=Fake(self.frames)
        p.check.side_effect=Stop("F12")
        with self.assertRaisesRegex(Stop,"F12"): play(p,self.cfg)
        self.assertFalse(p.actions)
        p=Fake(self.frames)
        tick=iter([0,0,0,0,20])
        with self.assertRaisesRegex(Stop,("окно возврата" if i18n.language=="ru" else "Refund window")): play(p,self.cfg,now=lambda:next(tick))
        self.assertFalse(p.actions)

    def test_invalid_limits(self):
        for v in (float("nan"),-1,0,True):
            self.cfg["limits"]["max_rolls"]=v
            with self.assertRaises(Stop): validate(self.cfg)
