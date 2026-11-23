# Analyse : un test Textual instable qui cachait un vrai défaut

Test concerné : `tests/test_textual_app.py::test_square_brackets_in_the_texts_are_displayed_literally_not_as_markup`. Correctif : commit `:bug:` du même jour.

## Symptôme

Le test échouait de temps en temps, **seulement quand tout le fichier était lancé**, jamais seul. Sur le code d'origine, un échec sur trois lancements du fichier (35 tests, ~45 s chacun).

## Méthode suivie

1. **Établir que l'échec ne vient pas de mon changement.** J'avais modifié `cli.py` juste avant. J'ai mis mes changements de côté (`git stash`) et relancé le fichier trois fois sur le code d'origine : un échec sur trois. Le défaut était donc antérieur.
2. **Reproduire en boucle, sans deviner.** Une boucle relançait le fichier avec `-x --tb=long` en sauvegardant chaque sortie, et s'arrêtait au premier échec (obtenu au 3ᵉ lancement). On ne conserve ainsi que la trace de l'échec, pas du bruit.
3. **Lire la vraie erreur, pas celle de la surface.** Le test affichait un `NoMatches` remonté à la ligne `async with app.run_test()`, donc *pas* dans le corps du test. L'application elle-même avait levé l'exception dans un rappel de minuteur : `_advance_spinner → _draw_progress → query_one("#progress")`.
4. **Formuler l'hypothèse et la confronter au code.** `_advance_spinner` est un minuteur de 0,1 s qui redessine le spinner tant que la progression est active. Ce test démarre la progression et ne l'arrête jamais : à la sortie du `run_test`, un tick du minuteur peut tomber après le retrait des widgets, donc `#progress` n'existe plus. Les autres tests appellent `stop_progress`, d'où leur stabilité.
5. **Écrire un test déterministe avant de corriger** (TDD) : démarrer la progression, fermer l'application, puis appeler `_advance_spinner()` à la main. Il échouait avec la même exception, à chaque fois.
6. **Corriger au bon endroit** : `_draw_progress` ignore un `#progress` introuvable (tick tardif pendant l'arrêt).
7. **Vérifier l'effet** : le fichier complet passe 6 fois de suite. La probabilité qu'un défaut qui échouait 1 fois sur 3 passe 6 fois par hasard est d'environ 9 % : c'est un indice solide, pas une preuve. Seul un nombre de lancements bien plus grand en donnerait une.

## Cause

Une course à l'arrêt entre le minuteur du spinner et le retrait des widgets.

## Ce n'était pas qu'un problème de test

Le même scénario existe en usage réel : quitter l'interface (Ctrl+C) **pendant qu'un tour est en cours**, donc avec la progression active. Un tick tardif pouvait lever une exception à la sortie. Depuis le commit qui laisse remonter les erreurs des rappels de l'interface (« Let the errors of a Textual UI callback surface »), cette exception n'est plus avalée : elle apparaît. Corriger le test (par exemple un `stop_progress` final) aurait caché le défaut sans le supprimer.

## Leçons

- **Un test instable est d'abord un signal**, pas un bruit : ici il pointait un défaut réel de l'application.
- **Reproduire avant de théoriser** : la boucle avec sauvegarde de la sortie a donné la trace en trois lancements.
- **Chercher où l'exception est levée**, pas où elle est affichée : la ligne du test (`async with`) n'était pas la cause.
- **Séparer ce que j'ai changé de ce qui était déjà cassé** avant de chercher : `git stash` a évité de perdre du temps sur une fausse piste.
- **Un test déterministe vaut mieux qu'une boucle de relances** : la boucle sert à trouver, le test déterministe à garder.

## Reste à surveiller

D'autres rappels de minuteur ou appels depuis un thread (`call_from_thread`) pourraient subir la même course pendant l'arrêt (par exemple `_draw_status`). Aucun échec observé à ce jour, mais ils n'ont pas été examinés.
