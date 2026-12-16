# Gear search production release · 13 December 2026

The live deployment includes the Retail and Forever picker changes through
a6366e740, the Forever auction listing fix 1694187c3 and the reviewed loot
checksum a91ef9070. The deployment uses the Retail simulator from b6db30da7.
The 32 Forever guide and artwork changes on the development branch are excluded.

The pre-release checks covered 379 Forever tests, 54 acceptance and monitoring
tests, 51 web test scripts and five live searches on development. The mixed
search recovered after deduplicating identical listings while retaining rejection
of conflicting copies.

On production the mixed Onyxia check returned a free wrist upgrade on a
controlled mage profile. The Retail chest check found four candidates with
unverified scaling and no confirmed DPS gain. English and Russian catalog and
Scholomance page text and links matched the previous release.
