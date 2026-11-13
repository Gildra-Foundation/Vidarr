"""Offline negative tests for cross-build compatibility using the checked-in real DB2 row."""
import importlib.util, json, pathlib, unittest

here=pathlib.Path(__file__).resolve().parent
spec=importlib.util.spec_from_file_location('builder',here/'build-auction-enhancement-catalog.py')
builder=importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)
snapshot=json.loads((here/'../data/wow/auction-enhancements/catalog.json').read_text())

class CompatibilityTests(unittest.TestCase):
    def test_real_enchant_schema_and_negative_changes(self):
        old=next(r['payload'] for r in snapshot['rows'] if r['table']=='SpellItemEnchantment' and r['id']==8020)
        current={**old,'ItemSquishEraID':'0'}
        self.assertTrue(builder.compatible_payload('SpellItemEnchantment',old,current))
        for key,value in [('Condition_ID','1'),('ItemLevelMax','120'),('EffectArg_0','999'),('ItemSquishEraID','1'),('UnknownConstraint','0')]:
            with self.subTest(key=key):
                self.assertFalse(builder.compatible_payload('SpellItemEnchantment',old,{**current,key:value}))
        missing=dict(current); missing.pop('RequiredSkillID')
        self.assertFalse(builder.compatible_payload('SpellItemEnchantment',old,missing))

    def test_no_general_missing_zero_equivalence(self):
        self.assertFalse(builder.compatible_payload('ItemSparse',{'ID':'244010'},{'ID':'244010','ItemSquishEraID':'0'}))

    def test_real_mapping_and_complete_proof(self):
        proof=next(p for p in snapshot['rankedCompatibilityProofs'] if p['itemId']==244010)
        mapping=next(r for r in snapshot['rankedMappings'] if r['id']==proof['qualityRowId'])
        self.assertEqual(mapping['payload']['SpellItemEnchantmentID'],'8020')
        self.assertEqual(proof['sourceBuild'],'12.1.5.70783')
        self.assertEqual({r['table'] for r in proof['rows']},{'Item','ItemSparse','ItemXItemEffect','ItemEffect','SpellEffect','SpellEquippedItems','CraftingData','SpellItemEnchantment'})

if __name__=='__main__': unittest.main()
