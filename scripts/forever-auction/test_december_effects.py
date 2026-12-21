import unittest
from copy import deepcopy
from types import SimpleNamespace

from verify_december_effects import RATES, verify_change


class DecemberEffects(unittest.TestCase):
    def test_only_exact_new_proc_metadata_allowed(self):
        old = SimpleNamespace(items={i:dict(itemEffects=[dict(buffId=s,proc={})])
                                     for i,(s,_,_) in RATES.items()})
        new = deepcopy(old)
        for i,(_,ppm,status) in RATES.items():
            new.items[i]["itemEffects"][0]["proc"] = {"ppm":ppm}
            new.items[i]["procRate"] = dict(kind=1,status=status,rate=ppm)
        verify_change(old,new)
        for i in RATES:
            for field,value in (("stats",[1]),("procRate",{}),("itemEffects",[])):
                wrong = deepcopy(new)
                wrong.items[i][field] = value
                with self.assertRaises(ValueError):
                    verify_change(old,wrong)
        with self.assertRaises(ValueError):
            verify_change(new,new)
