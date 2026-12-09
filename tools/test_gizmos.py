"""Checks of gizmos.py without the game: python tools/test_gizmos.py (silent when all is right)."""
import os, sys
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import gizmos

# names as Windows' text recognition read them on the run of 08/12
assert gizmos.gizmo_name("Coût nul 16") == "Coût nul"  # the thumb-up icon read as « 16 »
assert gizmos.gizmo_name("Amplificateur de | rebond") == "Amplificateur de rebond"
assert gizmos.gizmo_name("La meilleure attaque, | c'est la défense") == "La meilleure attaque, c'est la défense"
assert gizmos.gizmo_name("Armure au halo | ardènt") == "Armure au halo ardent"
assert gizmos.gizmo_name("Moteur de déferlement α") == "Moteur de déferlement"  # 2nd level of a gold one
assert gizmos.gizmo_name("halo | La meilleu | c'est la") is None  # cards spinning after « Réinitialiser »
assert gizmos.owned("Vaillance | Possédé : O") == 0
assert gizmos.owned("Possédé . O | Richesse") == 0
assert gizmos.owned("Surtension Possédé : 4") == 4
assert gizmos.owned("Richesse | Possédé") is None

run = gizmos.Run()
assert run.add("Coût nul", "choix", 1, "a|b|c")
assert not run.add("Coût nul", "boutique", 2)  # a blue or purple gizmo is taken once
assert run.add("Hyper sens", "choix", 3, "x|y|z") and run.add("Vigueur corporelle", "choix", 4, "x|y|z")
assert [i["name"] for i in run.items] == ["Coût nul", "Vigueur corporelle"]  # same choice closed again
for t in range(3):
    run.add("Moteur de déferlement", "choix", 5 + t)
assert not run.add("Moteur de déferlement", "choix", 9)  # a gold one 3 times
assert run.summary()[0] == ("Surtension", 4, [("Coût nul", 1, 1), ("Moteur de déferlement", 3, 2)])
assert not run.check({1: 4, 3: 1}) and len(run.items) == 5  # the cards agree
assert run.check({1: 0, 2: 0, 3: 0}) and run.items == []    # fewer than the list: a new run
