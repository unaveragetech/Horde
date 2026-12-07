"""Rank the XMage ability/effect classes our engine can't run yet, by how many currently-failing cards each blocks.

Needs `mtgengine/data/xmage_index.json` (python -m mtgengine.tools.xmage_index <mage checkout>).
'solo' = cards where that class is the ONLY unsupported one, i.e. the cards implementing it would unlock.
Run from the project root:  python -m mtgengine.tools.xmage_gap
"""
import json,re,collections
from mtgengine.cards import card_db
from mtgengine.abilities import coverage
d=json.load(open('mtgengine/data/xmage_index.json'))['cards']
db=card_db()
STRUCT=re.compile(r"^(Target|Filter|Static|Mage|Mode|Mana|Generic|Tap|Cost|Costs|.*Cost$|CardType|SubType|Enchant|Equip|Attach|Dynamic|.*Predicate|.*Filter|Ability|Simple|Common|Condition|.*Value$|Count|Permanent|.*Hint$|Mana.*|.*Mana$|Zone|Outcome|Duration|UUID|String|Integer|Object|Boolean|ArrayList|Set|List|HashSet)")
# classes the engine already executes
SUP={"SimpleStaticAbility":0,"SimpleActivatedAbility":0,"EntersBattlefieldTriggeredAbility":0,"CreateTokenEffect":1,"DrawCardSourceControllerEffect":1,
"DamageTargetEffect":1,"AddCountersSourceEffect":1,"BoostTargetEffect":1,"GainLifeEffect":1,"DestroyTargetEffect":1,"SacrificeSourceCost":1,
"AttacksTriggeredAbility":1,"BeginningOfUpkeepTriggeredAbility":1,"AddCountersTargetEffect":1,"BoostControlledEffect":1,"BoostSourceEffect":1,
"SpellCastControllerTriggeredAbility":1,"BeginningOfEndStepTriggeredAbility":1,"DiesSourceTriggeredAbility":1,"EquipAbility":1,"EnchantAbility":1,
"AttachEffect":1,"TapSourceCost":1,"GainAbilityAttachedEffect":1,"GainAbilityControlledEffect":1,"SacrificeTargetCost":0}
import collections
names={re.sub(r"[^a-z0-9]","",n.lower()):n for n in d}
tot=0;part=0;match=0
cnt=collections.Counter();solo=collections.Counter()
for (name,) in db.db.execute("select name from oracle where commander_legal='legal'"):
    key=re.sub(r"[^a-z0-9]","",name.lower())
    x=names.get(key)
    if not x: continue
    match+=1
    c=db.get(name)
    u,t=coverage(c)
    if t==0 or u==t: continue
    cl=[k for k in d[x]['classes'] if not STRUCT.match(k)]
    for k in cl: cnt[k]+=1
    if len(cl)==1: solo[cl[0]]+=1
TR=set("""EntersBattlefieldTriggeredAbility DiesSourceTriggeredAbility AttacksTriggeredAbility BeginningOfUpkeepTriggeredAbility
BeginningOfEndStepTriggeredAbility SpellCastControllerTriggeredAbility DealsCombatDamageToAPlayerTriggeredAbility
BeginningOfCombatTriggeredAbility SimpleActivatedAbility DrawCardSourceControllerEffect GainLifeEffect LoseLifeTargetEffect
LoseLifeSourceControllerEffect DamageTargetEffect AddCountersSourceEffect AddCountersTargetEffect BoostTargetEffect BoostSourceEffect
BoostControlledEffect DestroyTargetEffect ExileTargetEffect ReturnToHandTargetEffect ScryEffect SurveilEffect CreateTokenEffect
TapTargetEffect UntapTargetEffect SacrificeSourceCost TapSourceCost GainAbilityTargetEffect GainAbilityControlledEffect
GainAbilityAttachedEffect BoostEnchantedEffect BoostEquippedEffect FlyingAbility FirstStrikeAbility VigilanceAbility HasteAbility
LifelinkAbility DeathtouchAbility TrampleAbility ReachAbility MenaceAbility IndestructibleAbility HexproofAbility EnchantAbility
EquipAbility AttachEffect ReturnFromGraveyardToHandTargetEffect ReturnFromGraveyardToBattlefieldTargetEffect SearchLibraryPutInHandEffect
SearchLibraryPutInPlayEffect MillCardsControllerEffect DiscardControllerEffect DiscardTargetEffect BoostAllEffect DestroyAllEffect
DamagePlayersEffect AddCountersAllEffect""".split())
ok=0;allp=0
for (name,) in db.db.execute("select name from oracle where commander_legal='legal'"):
    x=names.get(re.sub(r"[^a-z0-9]","",name.lower()))
    if not x: continue
    c=db.get(name); u,t=coverage(c)
    if t==0 or u==t: continue
    allp+=1
    cl=[k for k in d[x]['classes'] if not STRUCT.match(k)]
    if all(k in TR for k in cl): ok+=1

print("---- blockers not yet supported (cards where it is the ONLY unsupported class)")
solo=collections.Counter(); anyc=collections.Counter()
for (name,) in db.db.execute("select name from oracle where commander_legal='legal'"):
    x=names.get(re.sub(r"[^a-z0-9]","",name.lower()))
    if not x: continue
    c=db.get(name); u,t=coverage(c)
    if t==0 or u==t: continue
    miss=[k for k in d[x]['classes'] if not STRUCT.match(k) and k not in TR]
    for k in miss: anyc[k]+=1
    if len(miss)==1: solo[miss[0]]+=1
import json as J
idx=J.load(open('mtgengine/data/xmage_index.json'))['class_samples']
for k,n in solo.most_common(45): print(f"{n:5} solo {anyc[k]:5} any  {k:42} {idx.get(k,[''])[0][:60]}")
