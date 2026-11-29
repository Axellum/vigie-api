# Installer Vigie dans Home Assistant

*[Read this guide in English](install-home-assistant.md)*

L'intégration donne à Home Assistant les vigilances météo officielles d'un lieu, les séismes proches, la météo du lieu et
une carte de tableau de bord. **Il vous faut Home Assistant 2026.10 ou plus récent, et rien d'autre** : ni clé, ni compte,
ni YAML ; l'instance publique et votre maison sont remplies pour vous. Ce n'est pas un service d'alerte officiel : suivez
les vigilances de vos autorités nationales.

Choisissez comment l'installer :

| [**Avec le Marketplace ou HACS**](#avec-le-marketplace-ou-hacs) (recommandé) | [**À la main**](#à-la-main) |
| :--- | :--- |
| Cinq étapes ; Home Assistant propose ensuite chaque mise à jour. | Copier un dossier, puis les mêmes étapes ; à refaire à chaque mise à jour. |

## Avec le Marketplace ou HACS

1. **Ajoutez le dépôt.**
   - *Home Assistant 2026.11 et plus récent* : *Paramètres → Marketplace → Add from link* (ajouter depuis un lien, en haut à
     droite), l'adresse `https://github.com/Axellum/vigie-api`, *Add*, et le type *Integration* s'il est demandé. La
     première fois, il demande une connexion à GitHub (connexion par code d'appareil : Home Assistant ne voit jamais votre
     mot de passe).
   - *Home Assistant 2026.10, avec [HACS](https://hacs.xyz)* :
     [**Ouvrir Vigie dans HACS**](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration),
     puis *Add*. Sans le lien : HACS, *⋮ → Custom repositories* (dépôts personnalisés), la même adresse, catégorie
     *Integration*.

2. **Installez-la.** Ouvrez « Vigie » : *Install* dans le Marketplace (une nouvelle intégration n'y demande pas de
   redémarrage), ou *Download* (télécharger) dans HACS, puis **redémarrez Home Assistant**.

3. **Ajoutez l'intégration.** *Paramètres → Appareils et services → Ajouter une intégration*, cherchez « Vigie ».

   <img src="images/ha-install-search.png" width="440" alt="La boîte de choix de marque de Home Assistant, avec la recherche Vigie : un résultat, Vigie, avec son icône en forme d'œil">

4. **Vérifiez le lieu, puis validez.** Tout arrive rempli : le nom (« Vigie » et le nom de votre maison), l'instance
   publique `https://vigie.auxfilsdesidees.fr`, et votre zone Maison sur la carte. Déplacez l'épingle pour un autre lieu
   (une maison de vacances, un bateau) ; puis validez, et terminez dans la boîte suivante.

   <img src="images/ha-install-form.png" width="440" alt="Le formulaire Surveiller un lieu (ici en anglais, Watch a place) : une courte description, puis le champ Nom rempli avec Vigie Biarritz">

5. **Ajoutez la carte** (facultatif). Modifiez un tableau de bord, ajoutez une carte, cherchez « Vigie », enregistrez.
   Rien à ajouter dans les ressources du tableau de bord : l'intégration apporte sa carte.

   <img src="images/ha-install-card-picker.png" width="260" alt="Le choix des cartes de Home Assistant, avec la recherche Vigie et l'aperçu de la carte Vigie">

> **C'est bon si** *Paramètres → Appareils et services → Vigie* montre un appareil au nom de l'entrée, avec ses entités :
> niveau maximal, vigilance active, vigilance, vigilance météo, les séismes et, avec la météo (cochée par défaut), la météo
> du lieu, la pluie dans l'heure, la prochaine pluie, la rafale la plus forte et la prochaine pleine mer. La carte montre le
> lieu, sa météo et les vigilances en cours :
>
> <img src="images/ha-install-card.png" width="400" alt="La carte Vigie dans un tableau de bord (ici en anglais) : Biarritz, une vigilance jaune vent, 15 degrés, de la pluie dans 40 minutes et les sept prochains jours">

<details>
<summary><b>Ça ne marche pas ?</b></summary>

- **« Vigie » n'est pas dans Ajouter une intégration** : Home Assistant n'a pas redémarré après le téléchargement (HACS, à
  la main) ; à la main, vérifiez que le résultat est `custom_components/vigie/manifest.json`.
- **« L'instance ne répond pas »** ou **« pas comme une API Vigie (/v1/health) »** : l'adresse est fausse, ou votre propre
  instance n'est pas joignable depuis Home Assistant. L'instance publique est `https://vigie.auxfilsdesidees.fr`.
- **« Ce lieu est déjà surveillé sur cette instance »** : une entrée lit déjà cette adresse et ce lieu (à environ 11 m
  près). Ajoutez un autre lieu comme une nouvelle entrée : une entrée par lieu.
- **La carte affiche « Configuration error »** juste après un redémarrage : rechargez la page.

</details>

## À la main

1. Copiez le dossier `custom_components/vigie` de [ce dépôt](https://github.com/Axellum/vigie-api) dans le dossier
   `custom_components` de la configuration de Home Assistant (le dossier de `configuration.yaml` ; créez
   `custom_components` s'il n'existe pas). Le résultat est `custom_components/vigie/manifest.json`.
2. **Redémarrez Home Assistant** : une nouvelle intégration personnalisée n'est trouvée qu'au démarrage.

Puis les étapes 3 à 5 ci-dessus. Chaque mise à jour redemande la même copie et le même redémarrage.

## Ensuite

Tout le reste est dans [la documentation complète de l'intégration](home-assistant.md) (en anglais) : ses
[options](home-assistant.md#configure) (intervalle de lecture, rayons des rivières et des séismes, la météo), chaque
[entité](home-assistant.md#entities) et la règle « inconnu n'est pas aucune », un exemple d'automatisation, la
[carte du tableau de bord](home-assistant.md#the-dashboard-card) et ses pages, et les [limites](home-assistant.md#limits).

Les captures viennent du test du dépôt lui-même : un Home Assistant qui n'a jamais tourné, en anglais, avec un utilisateur
de test, où le job `install` du workflow suit ces étapes à chaque changement de l'intégration. Le lieu est Biarritz, lu
sur des réponses enregistrées.
