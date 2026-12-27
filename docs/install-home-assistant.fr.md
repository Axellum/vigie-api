# Installer Vigie dans Home Assistant

*[Read this guide in English](install-home-assistant.md)*

Ce guide part de zéro : installer, choisir son lieu, poser la carte, recevoir une alerte, puis mettre à jour ou tout
retirer. **Vigie n'est pas un service d'alerte officiel** : suivez les vigilances de vos autorités nationales.

[Avant de commencer](#avant-de-commencer) · [1. Installer](#1-installer) · [2. Choisir son lieu](#2-choisir-son-lieu) ·
[3. Poser la carte](#3-poser-la-carte) · [4. Régler](#4-régler) · [5. Recevoir une alerte](#5-recevoir-une-alerte) ·
[Mettre à jour](#mettre-à-jour) · [Revenir en arrière](#revenir-en-arrière) · [Désinstaller](#désinstaller) ·
[Ça ne marche pas](#ça-ne-marche-pas)

## Avant de commencer

- **Home Assistant 2026.10 ou plus récent.** Votre version est dans *Paramètres → À propos*.
- **Un accès à Internet.** Vigie lit un serveur public (une « instance »), `https://vigie.auxfilsdesidees.fr`,
  déjà rempli pour vous. Il reçoit les coordonnées du lieu choisi. Vous pouvez aussi [faire tourner la vôtre](run.fr.md).
- **Aucune clé, aucun compte Vigie, aucun YAML.**
- **Un compte GitHub gratuit**, seulement pour le Marketplace ou HACS. La copie [à la main](#à-la-main) s'en passe.

## 1. Installer

| Votre cas | La méthode |
| :--- | :--- |
| Home Assistant 2026.11 ou plus récent | [Le Marketplace](#avec-le-marketplace) |
| Home Assistant 2026.10, avec HACS | [HACS](#avec-hacs) |
| Pas de compte GitHub, ou ni l'un ni l'autre | [À la main](#à-la-main) |

### Avec le Marketplace

1. Ouvrez *Paramètres → Marketplace*, puis *Ajouter grâce à un lien*, en haut à droite. La première fois, un avertissement
   est à cocher : ce que vous ajoutez tourne dans votre Home Assistant.
2. Collez `https://github.com/Axellum/vigie-api`, puis *Ajouter*. Chercher « Vigie » ne le trouve pas avant cette étape.

   <img src="images/ha-guide-link-fr.png" width="420" alt="La boîte Ajouter grâce à un lien GitHub, avec l'adresse de Vigie">

3. Home Assistant demande de connecter GitHub : il affiche un code, à saisir sur le site de GitHub. Il ne voit jamais votre
   mot de passe.
4. Ouvrez « Vigie », puis *Installer*. Une nouvelle intégration n'y demande pas de redémarrage.

### Avec HACS

1. Cliquez sur
   [**Ouvrir Vigie dans HACS**](https://my.home-assistant.io/redirect/hacs_repository/?owner=Axellum&repository=vigie-api&category=integration),
   puis *Add*. Sans le lien : HACS, ⋮ → *Custom repositories*, l'adresse `https://github.com/Axellum/vigie-api`, catégorie
   *Integration*.
2. Ouvrez « Vigie », puis *Download*.
3. **Redémarrez Home Assistant.**

### À la main

1. Téléchargez *Source code (zip)* de [la dernière version](https://github.com/Axellum/vigie-api/releases/latest), puis
   décompressez-le.
2. Ouvrez le dossier de configuration de Home Assistant, celui qui contient `configuration.yaml` (par exemple par le
   partage Samba). Créez-y un dossier `custom_components` s'il n'existe pas.
3. Copiez-y le dossier `custom_components/vigie` du zip. Vous devez obtenir `custom_components/vigie/manifest.json`.
4. **Redémarrez Home Assistant.** Sans cela, il ne trouve pas Vigie.

## 2. Choisir son lieu

1. Ouvrez *Paramètres → Appareils et services → Ajouter une intégration*, puis cherchez « Vigie ».

   <img src="images/ha-guide-search-fr.png" width="560" alt="La recherche d'une intégration : Vigie, avec son icône en forme d'œil">

2. Tout est déjà rempli, avec le lieu de votre maison. Pour un autre lieu, déplacez l'épingle ou cherchez une adresse
   (cette recherche part chez OpenStreetMap). Puis *Valider*. *Avancé* ne sert qu'à ceux qui font tourner leur propre
   instance de Vigie.

   <img src="images/ha-guide-form-fr.png" width="380" alt="Le formulaire Surveiller un lieu : le nom, la carte avec l'épingle, et Avancé, replié">

3. La boîte suivante propose une pièce. Choisissez-la, ou *Ignorer et terminer*.

**C'est bon si** l'appareil s'ouvre avec ses capteurs. « Inconnu » est normal pour les séismes et pour les événements tant
qu'il ne s'est rien passé ; « Vigilance active : Désactivé » veut dire qu'il n'y en a pas.

<img src="images/ha-guide-device-fr.png" width="560" alt="L'appareil Vigie Hossegor et ses capteurs : niveau maximal, pluie dans l'heure, prochaine pleine mer, vigilance">

Pour un deuxième lieu, recommencez ces trois étapes : une entrée par lieu.

## 3. Poser la carte

1. Ouvrez un tableau de bord, puis le crayon en haut à droite, et *Ajouter une carte*.
2. Onglet *Par carte*, cherchez « Vigie », puis cliquez dessus.

   <img src="images/ha-guide-picker-fr.png" width="560" alt="Le choix d'une carte, avec la recherche Vigie et un aperçu de la carte">

3. L'éditeur montre la carte à droite et ses réglages à gauche. *Enregistrer*, puis *Terminer*.

   <img src="images/ha-guide-editor-fr.png" width="620" alt="L'éditeur de la carte Vigie : le lieu, les plages à proximité et l'aperçu">

Il n'y a rien à ajouter dans les ressources du tableau de bord.

## 4. Régler

**La carte.** Crayon du tableau de bord, puis *Modifier* sous la carte. Tout se règle à l'écran : le lieu, les plages de la
page Mer, une station de ski (la page Montagne n'apparaît qu'ensuite), l'apparence. Chaque réglage est décrit dans
[la carte du tableau de bord](home-assistant.fr.md#la-carte-du-tableau-de-bord).

**Les relevés.** *Paramètres → Appareils et services → Vigie*, puis la roue dentée du lieu : la fréquence, la distance des
rivières et des séismes, la météo. Laissez *Météo du lieu* cochée : la carte s'en sert. Les autres valeurs de départ conviennent à la plupart des lieux.

<img src="images/ha-guide-options-fr.png" width="380" alt="Les options de Vigie : intervalle de relève, rayon des rivières, rayon et magnitude des séismes, météo du lieu">

**Le lieu ou son nom.** Au même endroit, ⋮ → *Reconfigurer*. Les entités sont gardées.

## 5. Recevoir une alerte

Cet exemple prévient quand une vigilance orange ou rouge arrive chez vous. Il se sert d'un blueprint, un modèle
d'automatisation à remplir. Pour être prévenu sur votre téléphone, installez-y d'abord l'application Home Assistant et
connectez-la à votre maison.

1. Cliquez sur ce bouton, puis *Aperçu*, puis *Importer un blueprint* :

   [![Importer : Vigilance orange ou rouge](https://my.home-assistant.io/badges/blueprint_import.svg)](https://my.home-assistant.io/redirect/blueprint_import/?blueprint_url=https%3A%2F%2Fgithub.com%2FAxellum%2Fvigie-api%2Fblob%2Fmain%2Fcustom_components%2Fvigie%2Fblueprints%2Fautomation%2Forange_or_red_warning.yaml)

2. Vous arrivez dans la liste *Paramètres → Automatisations et scènes → Blueprints*. Cliquez sur « Vigie: orange or red warning · vigilance orange ou rouge ».
3. Dans *Vigilance*, choisissez l'événement **Vigilance** de votre lieu, pas Séisme.
4. *Ajouter une action* : cherchez « notification », puis choisissez celle de votre téléphone (`notify.mobile_app_` suivi de son
   nom). Dans le message, écrivez par exemple `Vigilance {{ level }} : {{ headline }}`. Vigie remplace `{{ level }}` par le
   niveau, en anglais (*yellow*, *orange*, *red*), et `{{ headline }}` par le titre de la vigilance.
5. *Enregistrer*.

<img src="images/ha-guide-automation-fr.png" width="620" alt="L'automatisation remplie : l'événement Vigilance de Vigie Hossegor, les niveaux orange et rouge, une notification">

*L'image montre une notification dans Home Assistant même (« notification persistante »), pratique sans téléphone.*

**Pour l'essayer**, ouvrez le menu ⋮ de l'action, puis *Exécuter l'action* : la notification doit arriver, avec des
blancs à la place du niveau et du titre de la vigilance. N'utilisez pas *Exécuter les actions*, dans le menu du haut : sans vraie vigilance,
il échoue. Pour jouer une fausse vigilance de bout en bout, voyez
[Essayer sans attendre](home-assistant.fr.md#lessayer-sans-attendre-une-vigilance).

Trois autres automatisations sont prêtes : le linge avant la pluie, le store avant les rafales, l'arrosage sauf s'il pleut.
[Les importer](home-assistant.fr.md#automatisations-toutes-faites).

## Mettre à jour

- **Marketplace ou HACS** : Home Assistant annonce la mise à jour dans *Paramètres*. Installez-la, puis redémarrez.
- **À la main** : remplacez le dossier `custom_components/vigie` par celui de la nouvelle version, puis redémarrez.

Rechargez ensuite la page du tableau de bord. Vos lieux, vos cartes et vos automatisations restent. Les nouveautés sont dans
[les notes de version](https://github.com/Axellum/vigie-api/releases).

## Revenir en arrière

- **Marketplace** : ouvrez « Vigie », puis *Installer une autre version* dans son menu, et redémarrez.
- **HACS** : ouvrez « Vigie », téléchargez-la à nouveau en choisissant une version plus ancienne, puis redémarrez.
- **À la main** : remettez le dossier `custom_components/vigie` de
  [la version voulue](https://github.com/Axellum/vigie-api/releases), puis redémarrez.

Pour être tranquille, faites une sauvegarde de Home Assistant avant une mise à jour.

## Désinstaller

1. Supprimez les automatisations qui se servent de Vigie, et la carte de vos tableaux de bord.
2. *Paramètres → Appareils et services → Vigie*, ⋮ du lieu, puis *Supprimer*. Faites-le pour chaque lieu.

   <img src="images/ha-guide-menu-fr.png" width="560" alt="Le menu d'un lieu : recharger, reconfigurer, désactiver, supprimer">

3. Dans le Marketplace, ouvrez « Vigie », puis *Désinstaller* ; dans HACS, retirez-la depuis son menu ; à la main, supprimez le dossier `custom_components/vigie`.
4. Redémarrez Home Assistant.

## Ça ne marche pas

- **« Vigie » n'est pas dans Ajouter une intégration** : redémarrez Home Assistant. À la main, vérifiez aussi
  `custom_components/vigie/manifest.json` : un dossier `vigie` dans un autre dossier `vigie` ne marche pas.
- **« L'instance ne répond pas »** : l'adresse, sous *Avancé*, doit être `https://vigie.auxfilsdesidees.fr`. Si c'est votre propre instance,
  Home Assistant doit pouvoir la joindre.
- **« pas comme une API Vigie (/v1/health) »** : l'adresse répond, mais ce n'est pas Vigie. Corrigez-la.
- **« Ce lieu est déjà surveillé sur cette instance »** : ce lieu a déjà son entrée. Choisissez un autre point.
- **« Vigie » n'est pas dans le choix des cartes** : rechargez la page. Il faut au moins un lieu ajouté (étape 2).
- **La carte affiche « Configuration error »** : juste après un redémarrage, rechargez la page. Si vous avez supprimé tous
  vos lieux, supprimez aussi la carte.
- **La carte a gardé son ancien aspect après une mise à jour** : rechargez la page, ou fermez puis rouvrez l'application.
- **Les heures de la carte n'avancent plus** : l'instance ne répond pas. La carte garde les dernières données avec leur
  heure, et reprend seule.
- **Un capteur reste « Inconnu »** : c'est normal pour les séismes quand il n'y en a pas. Pour *Niveau maximal*, la source
  n'a pas répondu ou ne dit pas à quel endroit elle s'applique : ce n'est pas « aucune vigilance ». [Les limites, pays par
  pays](home-assistant.fr.md#limites).
- **La notification n'arrive pas** : essayez l'action seule, comme à l'étape 5. Si rien n'arrive, regardez les notifications
  de l'application sur le téléphone. Une vigilance déjà en cours quand Home Assistant démarre ne prévient pas.
- **Pas de page Montagne** : ajoutez une station dans l'éditeur de la carte.

Rien de tout cela ? [Ouvrez une demande](https://github.com/Axellum/vigie-api/issues) avec le fichier de ⋮ → *Télécharger
les diagnostics* : vos coordonnées et l'adresse de l'instance en sont retirées. C'est un projet personnel, partagé au cas où
il servirait : je réponds quand je peux.

## Pour aller plus loin

[La référence de l'intégration](home-assistant.fr.md) décrit chaque [entité](home-assistant.fr.md#entités), la règle
« inconnu n'est pas aucune », les [options](home-assistant.fr.md#configurer) et la carte page par page.

*Les captures viennent d'un Home Assistant neuf, avec Hossegor comme lieu.*
