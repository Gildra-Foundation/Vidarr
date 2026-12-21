import unittest

from fight_overlap import Ledger


def request(seed=41, **sim):
    return dict(raid={"gear":[1]},encounter={"duration":120},
                simOptions=dict(randomSeed=str(seed),iterations=2,useLabeledRands=True,**sim))


class TestLedger(unittest.TestCase):
    def test_partial_and_split(self):
        ledger=Ledger()
        ledger.record(request(),[10,12])
        self.assertEqual(ledger.report(),dict(requests=1,fights=2,repeated=0))
        ledger.reset_counts()
        ledger.record(request(42),[12,14])
        self.assertEqual(ledger.report(),dict(requests=1,fights=2,repeated=1))
        with self.assertRaises(ValueError):
            ledger.record(request(42),[15,14])

    def test_encounter_gear_options_and_seed(self):
        ledger=Ledger()
        for row in (request(),request(51),request(other=1),dict(request(),raid={}),
                    dict(request(),encounter={"duration":121})):
            ledger.record(row,[11,12])
        self.assertEqual(ledger.report()["repeated"],0)

    def test_unsafe_sequence_is_whole_request_only(self):
        for changed in (dict(encounter={"durationVariation":.1}),dict(encounter={"useHealth":True}),
                        dict(simOptions={"iterations":2,"randomSeed":"41","useLabeledRands":False})):
            ledger=Ledger()
            row=dict(request(),**changed)
            ledger.record(row,[1,2])
            ledger.record(dict(row,simOptions=dict(row["simOptions"],randomSeed="42")),[3,4])
            self.assertEqual(ledger.report()["repeated"],0)
            ledger.record(row,[1,2])
            self.assertEqual(ledger.report()["repeated"],2)

    def test_invalid_scores(self):
        for values in ([1],[1,float("nan")]):
            with self.assertRaises(ValueError):
                Ledger().record(request(),values)
