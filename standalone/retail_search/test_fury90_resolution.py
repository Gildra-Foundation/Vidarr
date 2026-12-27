from dataclasses import replace
from unittest import TestCase
from unittest.mock import Mock

from .fury90_outfits import Outfit
from .fury90_picker import resolved
from .fury90_session import run
from .fury_slot_combat import Item
from .test_fury90_picker import pick


class PhysicalIdentity(TestCase):
    def test_only_resolve_opaque_items_when_every_piece_is_known(self):
        one, two = pick("HEAD", 1), pick("HANDS", 2)
        original = Outfit((one, two), ())
        a = replace(one, item=Item(1, 20, (1, 0, 0, 0), 10, ()))
        b = replace(two, item=replace(a.item, ident=2))
        good = replace(original, picks=(a, b))
        policy = Mock()
        policy.resolve.return_value = good
        self.assertIs(resolved(original, {}, policy), good)
        policy.resolve.assert_called_once_with(original, {})
        self.assertIs(resolved(good, {}, policy), good)
        policy.resolve.assert_called_once()
        self.assertIs(resolved(original, {}, None), original)
        policy.resolve.return_value = None
        self.assertIs(resolved(original, {}, policy), original)
        for altered in (
            (a, two),
            (b, a),
            (a,),
            (a, replace(b, item=a.item)),
            (a, replace(b, command="other")),
        ):
            policy.resolve.return_value = replace(good, picks=altered)
            with self.assertRaises(ValueError):
                resolved(original, {}, policy)

    def test_require_joint_search(self):
        with self.assertRaises(ValueError):
            run(None, None, None, passive=True)
