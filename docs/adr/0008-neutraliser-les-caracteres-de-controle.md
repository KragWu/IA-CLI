# 0008. Neutraliser les caractères de contrôle avant tout affichage

- **Statut** : accepté
- **Date** : 2026-11-23 (décision antérieure, formalisée ici)
- **Sources** : commits `555d523`, `992e837`, `d934113`, `3151d0b`, `94311f4`, `295f4c2` ; `src/iacli/domain/text.py` ; `tests/test_terminal_safety.py`

## Contexte

Le texte affiché vient du modèle ou d'un dépôt, donc d'une source non fiable. Des séquences d'échappement (ESC, retour chariot, C1) ou des caractères invisibles et d'inversion du sens d'écriture (U+202E, bloc « tag ») peuvent réécrire l'écran, masquer une commande à confirmer ou tromper l'utilisateur.

## Décision

Tout texte affiché par le presenter (réponse, erreur, diff, chemin, commande à confirmer, nom d'outil) passe par `neutralize_control_characters`. Deviennent des séquences visibles (`\x1b`, `‮`) :

- les caractères de contrôle C0 et C1 ;
- tous les caractères Unicode de catégorie « format » (`Cf`), les séparateurs de ligne et de paragraphe (`Zl`, `Zp`), U+034F et les « fillers » hangul ;
- **sauf** U+200C et U+200D, que les emojis composés et le persan exigent, et sauf saut de ligne et tabulation.

### Comment la règle a évolué (revues du 19 novembre)

1. Série de correctifs sur les noms d'outils, noms d'action et notices (`992e837`, `d934113`), après une revue.
2. Première liste explicite des caractères bidirectionnels et de largeur nulle (`3151d0b`), suite à une revue qui a décrit l'attaque « Trojan Source ».
3. Revue suivante : le bloc « tag » (U+E0000) et U+00AD manquaient. Plutôt qu'allonger la liste, remplacement par la **catégorie Unicode** (`94311f4`, `34aca17`) : cela couvre aussi les futurs ajouts d'Unicode. U+034F, de catégorie `Mn`, a été trouvé par un test écrit d'abord.

## Alternatives écartées

- Liste fixe de caractères dangereux : incomplète deux fois de suite.
- Confiance dans le terminal : inacceptable pour un écran de confirmation.
- Échapper aussi U+200C/U+200D : abîmerait des réponses légitimes.

## Conséquences

- Positives : l'utilisateur voit ce qu'il approuve vraiment ; la règle est dans le domaine, donc partagée par la console et Textual ; un test fige les emojis composés, le persan et les accents combinants.
- Négatives : quelques signes arabes de catégorie `Cf` (U+0600 à U+0605, U+06DD) sont échappés ; le texte reste lisible.
