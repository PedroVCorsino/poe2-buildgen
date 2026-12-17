# Discovery evaluation (step 9)

Scripted runs of `knowledge/discovery_cases.json`: the AI's first reading of the request, then rounds of questions answered by a persona, then the recommendation. **To be judged by a human** (criterion: at most ~8 questions, the confirmed profile matches what the person meant, the top 3 contains what an experienced player would pick).

## magic-fast: “Gosto de magia e de me sentir rápido.”

- Questions asked (3): magic, defence, complexity
- Profile: said magic +1, speed +2, complexity +0.5, defence evasion +2; deduced -; open range, tank, minion, clear
- Expected by a player (I): a Monk (Invoker) with elemental quarterstaff strikes, or a fast caster (Stormweaver/Chronomancer) — Monk preferred if 'magic' means elemental effects

| # | Concept | Weapons | Why | Gives up | Also |
|---|---|---|---|---|---|
| 1 | Huntress / Amazon + Thunderous Leap | spear | speed, defence:evasion, magic | main skill only from level 31 (level with another skill) | Explosive Spear, Glacial Lance, Lightning Spear |
| 2 | Monk / Acolyte of Chayula + Gathering Storm | quarterstaff | speed, magic, defence:evasion | main skill only from level 52 (level with another skill) | Glacial Cascade, Storm Wave, Snap |
| 3 | Huntress / Spirit Walker + Thunderous Leap | spear | speed, defence:evasion, magic | main skill only from level 31 (level with another skill) | Explosive Spear, Glacial Lance, Lightning Spear |
| 4 | Ranger / Pathfinder + Shockchain Arrow | bow | speed, defence:evasion, magic | main skill only from level 41 (level with another skill) | Electrocuting Arrow, Freezing Salvo, Gas Arrow |
| 5 | Huntress / Ritualist + Thunderous Leap | spear | speed, defence:evasion, magic | main skill only from level 31 (level with another skill) | Explosive Spear, Glacial Lance, Lightning Spear |

## tank-hits-hard: “Quero um tanque que bate forte.”

- Questions asked (4): speed, minion, element, defence
- Profile: said speed -1.5, tank +2, minion -2, element physical +2, defence armour +2; deduced clear -0.5; open magic, range, complexity
- Expected by a player (I): Warrior (Smith of Kitava / Titan / Warbringer) with mace slams, or a Duelist/Knight with block

| # | Concept | Weapons | Why | Gives up | Also |
|---|---|---|---|---|---|
| 1 | Warrior / Smith of Kitava + Boneshatter | mace | little minion, tank, element:physical | - | Rolling Slam, Armour Breaker, Sunder |
| 2 | Warrior / Titan + Armour Breaker | mace | little minion, element:physical, tank | - | Boneshatter, Sunder, Earthquake |
| 3 | Warrior / Warbringer + Armour Breaker | mace | little minion, element:physical, tank | - | Boneshatter, Sunder, Earthquake |
| 4 | Duelist / Knight + Bloodied Blade | sword | little minion, element:physical, tank | - | Gladiator's Prowess, Sand Scour, Worldcutter |
| 5 | Duelist / Master at Arms + Bloodied Blade | sword | little minion, element:physical, tank | - | Gladiator's Prowess, Sand Scour, Worldcutter |

Top 3 close: would ask `complexity` next.

## lazy-summoner: “Quero um invocador preguiçoso, que os bichos façam tudo.”

- Questions asked (2): tank, defence
- Profile: said tank +0.5, minion +2, complexity -2, defence es +2; deduced -; open magic, speed, range, clear
- Expected by a player (I): Witch (Infernalist or Lich) or Druid (Shaman) with minions

| # | Concept | Weapons | Why | Gives up | Also |
|---|---|---|---|---|---|
| 1 | Witch / Infernalist + Raise Zombie | minion | minion, defence:es, little complexity | - | Unearth, Bone Cage, Contagion |
| 2 | Witch / Lich + Raise Zombie | minion | minion, defence:es, little complexity | - | Unearth, Bone Cage, Contagion |
| 3 | Witch / Blood Mage + Raise Zombie | minion | defence:es, minion, little complexity | - | Unearth, Bone Cage, Contagion |
| 4 | Sorceress / Disciple of Varashta + Unearth | caster | defence:es, minion, little complexity | - | Raise Zombie, Bone Cage, Contagion |
| 5 | Sorceress / Stormweaver + Unearth | caster | defence:es, minion, little complexity | - | Raise Zombie, Bone Cage, Contagion |

Top 3 close: would ask `magic` next.

## screen-clearing-archer: “Um arqueiro que limpa a tela rápido.”

- Questions asked (2): speed, defence
- Profile: said speed +2, range +2, clear +2, defence evasion +2; deduced -; open magic, tank, minion, complexity
- Expected by a player (I): Ranger (Deadeye/Pathfinder) with bow area skills

| # | Concept | Weapons | Why | Gives up | Also |
|---|---|---|---|---|---|
| 1 | Ranger / Pathfinder + Electrocuting Arrow | bow | range, clear, weapon | - | Freezing Salvo, Gas Arrow, Lightning Arrow |
| 2 | Ranger / Deadeye + Electrocuting Arrow | bow | range, clear, weapon | - | Freezing Salvo, Gas Arrow, Lightning Arrow |
| 3 | Huntress / Amazon + Electrocuting Arrow | bow | range, clear, weapon | - | Freezing Salvo, Gas Arrow, Lightning Arrow |
| 4 | Huntress / Spirit Walker + Electrocuting Arrow | bow | range, clear, weapon | - | Freezing Salvo, Gas Arrow, Lightning Arrow |
| 5 | Huntress / Ritualist + Electrocuting Arrow | bow | range, clear, weapon | - | Freezing Salvo, Gas Arrow, Lightning Arrow |

## dark-poison-no-traps: “Curto coisa sombria, veneno e caos. Nada de traps.”

- Questions asked (7): speed, tank, magic, range, element, defence, minion
- Profile: said magic +1, speed +1, range +0.5, tank +0.5, minion 0, element chaos +2, defence evasion +2; deduced -; open complexity, clear; hard: no trap, no mine
- Expected by a player (I): Shadow/Huntress/Witch with chaos or poison skills (e.g. Lich chaos spells, poison projectiles)

| # | Concept | Weapons | Why | Gives up | Also |
|---|---|---|---|---|---|
| 1 | Ranger / Pathfinder + Gas Arrow | bow | element:chaos, defence:evasion, speed | - | Poisonburst Arrow, Vine Arrow, Toxic Growth |
| 2 | Ranger / Deadeye + Gas Arrow | bow | element:chaos, defence:evasion, range | - | Poisonburst Arrow, Vine Arrow, Toxic Growth |
| 3 | Huntress / Amazon + Cobra Lash | dagger | element:chaos, defence:evasion, speed | - | Ethereal Knives, Pestilent Volley, Gas Arrow |
| 4 | Monk / Acolyte of Chayula + Dark Effigy | caster | element:chaos, magic, speed | main skill only from level 31 (level with another skill) | Essence Drain, Contagion, Hexblast |
| 5 | Mercenary / Gemling Legionnaire + Gas Grenade | crossbow | element:chaos, defence:evasion, range | - | Cobra Lash, Ethereal Knives, Pestilent Volley |

Total questions over 5 requests: 18 (max per request: 7).
