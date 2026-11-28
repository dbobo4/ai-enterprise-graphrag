# Benchmark answers

HelioWorks has 34 synthetic business documents and 170 chunks, split at 650 characters with 65-character overlap. Vector Standard retrieves 4 excerpts per question (2.35% of the chunks). All modes use the same 12 seed-only questions.

- Vector Standard: one vector search, top_k=4.
- Vector Multi-step: up to three dependent vector searches, with verified extraction and one retry when needed.
- Graph RAG: validated read templates over reviewed facts, with selected supporting chunks; meeting and email-only facts can be unsupported.

Source coverage measures retrieved expected documents, not answer correctness. Times describe these runs, not a performance guarantee. Model calls include planning, extraction retries and answer generation. Counts cover finished questions, exclude readiness checks and are unavailable for errors. Embedding calls, token usage and monetary cost are not estimated.

## Results

| Mode | Category | Finished | Source coverage | Average time |
|---|---|---:|---:|---:|
| Vector Standard | Overall | 12/12 | 62.5% | 2.53 s |
| Vector Standard | local | 4/4 | 75.0% | 2.54 s |
| Vector Standard | multi-hop | 4/4 | 75.0% | 2.07 s |
| Vector Standard | global | 4/4 | 37.5% | 2.97 s |
| Vector Multi-step | Overall | 12/12 | 76.4% | 7.25 s |
| Vector Multi-step | local | 4/4 | 100.0% | 7.59 s |
| Vector Multi-step | multi-hop | 4/4 | 91.7% | 8.99 s |
| Vector Multi-step | global | 4/4 | 37.5% | 5.17 s |
| Graph RAG | Overall | 12/12 | 91.7% | 5.53 s |
| Graph RAG | local | 4/4 | 75.0% | 4.80 s |
| Graph RAG | multi-hop | 4/4 | 100.0% | 4.62 s |
| Graph RAG | global | 4/4 | 100.0% | 7.17 s |

Averages include finished questions, including incomplete retrieval; errors are listed below.

Vector Standard — completed 2026-11-18T01:08:35.955600+00:00; 12 model calls, 12 vector searches.

Vector Multi-step — completed 2026-11-18T01:09:57.582588+00:00; 45 model calls, 20 vector searches.

Graph RAG — completed 2026-11-18T01:11:38.611482+00:00; 23 model calls, 22 graph queries.

## Answers

### Q01 · local — Ki vezeti a Project Atlas Archive programot, és melyik napra tervezik az indulását?

Expected answer:

> Nóra Váradi; 2027-02-12.

Relevant sources: projects/atlas-archive.md.

**Vector Standard**

> A Project Atlas Archive programot Nóra Váradi vezeti, a tervezett indulás napja 2027. február 12. [Source: projects/atlas-archive.md#0]

Retrieved sources: projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, meetings/atlas-operations.md#0.

Source coverage: 100.0% · Time: 2.09 s · Evidence: Expected sources found · 1 model calls, 1 vector searches.

**Vector Multi-step**

> A Project Atlas Archive programot Nóra Váradi vezeti, és a tervezett indulása 2027. február 12. [Source: projects/atlas-archive.md#0]

Retrieved sources: projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, vendors/safedesk.md#0, people/roles.md#3, people/roles.md#0.

Source coverage: 100.0% · Time: 8.61 s · Evidence: Expected sources found · 5 model calls, 2 vector searches.

**Graph RAG**

> A Project Atlas Archive programot Nóra Váradi vezeti, és az indulását 2027. február 12-re tervezik. [Source: projects/atlas-archive.md#0]

Retrieved sources: projects/atlas-archive.md#0.

Source coverage: 100.0% · Time: 7.10 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q02 · local — Hány napra engedélyezhető először egy ideiglenes külsős fiók, és mennyivel a lejárat előtt kell kérni a megújítását?

Expected answer:

> Legfeljebb 30 napra; a megújítási kérelmet 5 nappal a lejárat előtt kell benyújtani.

Relevant sources: policies/access.md.

**Vector Standard**

> A rendelkezésre álló források nem tartalmaznak információt az ideiglenes külsős fiók első engedélyezési időtartamáról vagy a megújítás kérésének határidejéről.

Retrieved sources: vendors/novacloud.md#2, projects/beacon.md#0, projects/atlas.md#3, projects/atlas.md#4.

Source coverage: 0.0% · Time: 2.61 s · Evidence: Some expected sources missing · 1 model calls, 1 vector searches.

Note: Some expected source documents were not retrieved.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources: vendors/clearid.md#0, policies/access.md#0, projects/beacon-lab.md#0, projects/bridge.md#0, projects/beacon.md#0, vendors/greenwire.md#3, projects/beacon.md#5, vendors/novacloud.md#2.

Source coverage: 100.0% · Time: 7.15 s · Evidence: Intermediate evidence unverified · 4 model calls, 2 vector searches.

Note: A search step returned no evidence or its extracted answer could not be verified after one retry.

**Graph RAG**

> Egy ideiglenes külsős fiók kezdetben legfeljebb 30 napra engedélyezhető. A megújítást a lejárat előtt 5 nappal kell kérni. [Source: policies/access.md#0]

Retrieved sources: policies/access.md#0.

Source coverage: 100.0% · Time: 4.21 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q03 · local — Mi okozta a Project Bridge 2026. október 9-i onboarding elakadását, és hány jelentkezést érintett?

Expected answer:

> A külső személyazonosság-ellenőrző szolgáltatás ismételt időtúllépése; 18 jelentkezést érintett.

Relevant sources: incidents/bridge.md.

**Vector Standard**

> Az elakadást a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták; 18 jelentkezést érintett. [Source: incidents/bridge.md#0]

Retrieved sources: incidents/bridge.md#0, projects/bridge.md#0, projects/bridge-north.md#0, vendors/clearid.md#0.

Source coverage: 100.0% · Time: 3.11 s · Evidence: Expected sources found · 1 model calls, 1 vector searches.

**Vector Multi-step**

> Az elakadást a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták, és 18 jelentkezést érintett. [Source: incidents/bridge.md#0]

Retrieved sources: incidents/bridge.md#0, projects/bridge.md#0, projects/bridge-north.md#0, incidents/bridge-north.md#0, projects/bridge.md#6, vendors/clearid.md#1, incidents/bridge.md#2.

Source coverage: 100.0% · Time: 8.25 s · Evidence: Expected sources found · 4 model calls, 2 vector searches.

**Graph RAG**

> Az elakadást a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták, és 18 jelentkezést érintett. [Source: incidents/bridge.md#0]

Retrieved sources: incidents/bridge.md#0.

Source coverage: 100.0% · Time: 4.42 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q04 · local — Mennyi időt engedélyeztek a Project Atlas visszaállítására a 2026. október 22-i üzemeltetési próbán?

Expected answer:

> 35 percet, a visszaállítás elrendelésétől az első új kérés elfogadásáig; az utólagos egyeztetés ezen kívül esik.

Relevant sources: meetings/atlas-operations.md.

**Vector Standard**

> 35 percet engedélyeztek a visszaállításra. [Source: meetings/atlas-operations.md#0]

Retrieved sources: projects/atlas-archive.md#0, projects/atlas.md#0, meetings/atlas-operations.md#0, vendors/dataloom.md#0.

Source coverage: 100.0% · Time: 2.34 s · Evidence: Expected sources found · 1 model calls, 1 vector searches.

**Vector Multi-step**

> 35 percet engedélyeztek a visszaállításra. [Source: meetings/atlas-operations.md#0]

Retrieved sources: projects/atlas.md#0, projects/atlas-archive.md#0, meetings/atlas-operations.md#0, vendors/dataloom.md#0.

Source coverage: 100.0% · Time: 6.34 s · Evidence: Expected sources found · 3 model calls, 1 vector searches.

**Graph RAG**

> A gráfos keresés ezt a kérdést még nem támogatja. Projektekre, vezetőikre, részlegekre, beszállítókra, incidensekre és az ideiglenes fiókokra lehet rákérdezni.

Retrieved sources: none.

Source coverage: 0.0% · Time: 3.47 s · Evidence: Question unsupported · 1 model calls.

Note: The question is outside the reviewed graph operations.

### Q05 · multi-hop — Melyik részlegen dolgozik a ClearID Kft. által támogatott projekt vezetője?

Expected answer:

> HR: a ClearID Kft. a Project Bridge szolgáltatója, a projektet Tamás Fekete vezeti, aki a HR-en dolgozik.

Relevant sources: vendors/clearid.md, projects/bridge.md, people/roles.md.

**Vector Standard**

> A források nem azonosítják a ClearID Kft. által támogatott projekt vezetőjét, ezért nem állapítható meg, melyik részlegen dolgozik. [Source: vendors/clearid.md#0]

Retrieved sources: vendors/clearid.md#0, vendors/clearid-audit.md#0, people/roles.md#3, people/roles.md#4.

Source coverage: 66.7% · Time: 1.98 s · Evidence: Some expected sources missing · 1 model calls, 1 vector searches.

Note: Some expected source documents were not retrieved.

**Vector Multi-step**

> A ClearID Kft. a Project Bridge-et támogatja, amelynek vezetője Tamás Fekete. Ő a HR részlegen dolgozik. [Source: vendors/clearid.md#0] [Source: people/roles.md#1]

Retrieved sources: vendors/clearid.md#0, vendors/clearid-audit.md#0, company.md#0, projects/atlas.md#0, projects/bridge.md#0, projects/bridge-north.md#0, vendors/greenwire.md#0, projects/beacon.md#0, people/roles.md#1, people/roles.md#4, people/roles.md#3, people/roles.md#0.

Source coverage: 100.0% · Time: 11.35 s · Evidence: Expected sources found · 5 model calls, 3 vector searches.

**Graph RAG**

> A projekt vezetője a HR-részlegen dolgozik. [Source: people/roles.md#1]

Retrieved sources: people/roles.md#1, projects/bridge.md#0, vendors/clearid.md#0.

Source coverage: 100.0% · Time: 4.11 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q06 · multi-hop — Ki vezeti a DataLoom adattárolási szolgáltatását használó projektet?

Expected answer:

> Nóra Váradi vezeti a Project Atlas Archive programot, amelyhez a DataLoom Zrt. archívumtárolást biztosít.

Relevant sources: vendors/dataloom.md, projects/atlas-archive.md.

**Vector Standard**

> Az archív tárolást használó projektet Nóra Váradi vezeti. [Forrás: projects/atlas-archive.md#0]

Retrieved sources: vendors/dataloom.md#0, projects/atlas-archive.md#0, projects/atlas.md#0, people/roles.md#3.

Source coverage: 100.0% · Time: 2.38 s · Evidence: Expected sources found · 1 model calls, 1 vector searches.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources: vendors/dataloom.md#0, projects/atlas-archive.md#0, projects/beacon-lab.md#0, projects/atlas-archive.md#6.

Source coverage: 100.0% · Time: 5.93 s · Evidence: Intermediate evidence unverified · 3 model calls, 1 vector searches.

Note: A search step returned no evidence or its extracted answer could not be verified after one retry.

**Graph RAG**

> A DataLoom adattárolási szolgáltatását használó projektet Nóra Váradi vezeti. [Source: projects/atlas-archive.md#0; vendors/dataloom.md#0]

Retrieved sources: projects/atlas-archive.md#0, vendors/dataloom.md#0.

Source coverage: 100.0% · Time: 4.96 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q07 · multi-hop — Mely beszállítók szolgáltatásait használja a 2026. szeptember 18-i API-incidens projektje, és mi a feladatuk?

Expected answer:

> A Project Atlas a NovaCloud Ltd. menedzselt API gateway hostingját és a SafeDesk Kft. riasztásfigyelését használja. A kapcsolat nem jelenti a beszállítók hibáztatását.

Relevant sources: incidents/atlas.md, vendors/novacloud.md, vendors/safedesk.md.

**Vector Standard**

> A források nem neveznek meg beszállítókat, ezért nem áll rendelkezésre elég információ annak megállapításához, hogy mely beszállítók szolgáltatásait használja a projekt, vagy mi a feladatuk. A beszámoló csak azt írja, hogy a 2026. szeptember 18-i Atlas API-incidenst egy telepítéskor bevezetett hibás átjáró-útválasztási szabály okozta. [Source: incidents/atlas.md#0]

Retrieved sources: projects/atlas.md#0, incidents/atlas.md#0, projects/atlas-archive.md#0, projects/beacon.md#0.

Source coverage: 33.3% · Time: 2.39 s · Evidence: Some expected sources missing · 1 model calls, 1 vector searches.

Note: Some expected source documents were not retrieved.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources: incidents/atlas.md#0, projects/atlas.md#0, projects/beacon.md#0, incidents/bridge.md#0, projects/atlas-archive.md#0, vendors/dataloom.md#0, vendors/safedesk.md#0.

Source coverage: 66.7% · Time: 10.65 s · Evidence: Intermediate evidence unverified · 4 model calls, 2 vector searches.

Note: A search step returned no evidence or its extracted answer could not be verified after one retry.

**Graph RAG**

> A 2026. szeptember 18-i API-incidens a Project Atlas projektet érintette. A projekt a NovaCloud Ltd. felügyelt API-átjáró-tárhelyszolgáltatását használja, amely az átjárókörnyezetet, a tanúsítványok karbantartását és a telepítési időszakokban elérhető eszkalációs útvonalat biztosítja. [Source: incidents/atlas.md#0] [Source: vendors/novacloud.md#0]
>
> A Project Atlas a SafeDesk Kft. riasztásfigyelő szolgáltatását is igénybe veszi; a forrás a feladatát riasztásfigyelésként nevezi meg. [Source: vendors/safedesk.md#0]

Retrieved sources: incidents/atlas.md#0, vendors/novacloud.md#0, vendors/safedesk.md#0.

Source coverage: 100.0% · Time: 6.18 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q08 · multi-hop — Melyik részlegen dolgozik a Project Atlas Archive vezetője?

Expected answer:

> Operations; a vezető Nóra Váradi.

Relevant sources: projects/atlas-archive.md, people/roles.md.

**Vector Standard**

> A Project Atlas Archive vezetője, Nóra Váradi az Operations részlegen dolgozik. [Source: people/roles.md#3]

Retrieved sources: projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, people/roles.md#3.

Source coverage: 100.0% · Time: 1.55 s · Evidence: Expected sources found · 1 model calls, 1 vector searches.

**Vector Multi-step**

> A Project Atlas Archive vezetője, Nóra Váradi az Operations részlegen dolgozik. [Source: people/roles.md#3]

Retrieved sources: projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, incidents/atlas.md#0, people/roles.md#3, people/roles.md#0, people/roles.md#4, emails/atlas-window.md#0.

Source coverage: 100.0% · Time: 8.04 s · Evidence: Expected sources found · 4 model calls, 2 vector searches.

**Graph RAG**

> A Project Atlas Archive vezetője, Nóra Váradi az Operations részlegen dolgozik. [Source: people/roles.md#3]

Retrieved sources: people/roles.md#3, projects/atlas-archive.md#0.

Source coverage: 100.0% · Time: 3.23 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q09 · global — Sorold fel a jóváhagyott projekteket a vezetőjükkel és a tervezett indulási dátumukkal!

Expected answer:

> Atlas — Nóra Varga, 2026-11-15; Atlas Archive — Nóra Váradi, 2027-02-12; Beacon — Réka Kiss, 2027-01-20; Beacon Lab — Péter Varga, 2026-12-15; Bridge — Tamás Fekete, 2026-12-01; Bridge North — Miklós Fekete, 2027-01-11.

Relevant sources: projects/atlas.md, projects/atlas-archive.md, projects/beacon.md, projects/beacon-lab.md, projects/bridge.md, projects/bridge-north.md.

**Vector Standard**

> - **Project Atlas** — vezetője Nóra Varga; tervezett indulás: **2026. november 15.** [Source: projects/atlas.md#0]
> - **Project Beacon** — vezetője Réka Kiss; tervezett indulás: **2027. január 20.** [Source: projects/beacon.md#0]
> - **Project Atlas Archive** — vezetője Nóra Váradi; tervezett indulás: **2027. február 12.** [Source: projects/atlas-archive.md#0]
>
> A források a projekteket nem nevezik kifejezetten „jóváhagyottnak”, ezért erről nem áll rendelkezésre elegendő információ.

Retrieved sources: projects/beacon.md#0, projects/atlas.md#0, people/roles.md#3, projects/atlas-archive.md#0.

Source coverage: 50.0% · Time: 2.53 s · Evidence: Some expected sources missing · 1 model calls, 1 vector searches.

Note: Some expected source documents were not retrieved.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources: projects/beacon.md#0, projects/atlas-archive.md#0, people/roles.md#3, projects/atlas.md#0.

Source coverage: 50.0% · Time: 5.40 s · Evidence: Intermediate evidence unverified · 3 model calls, 1 vector searches.

Note: A search step returned no evidence or its extracted answer could not be verified after one retry.

**Graph RAG**

> A forrásokban szereplő projektek, vezetőik és tervezett indulási dátumaik:
>
> | Projekt | Vezető | Tervezett indulás |
> |---|---|---|
> | Project Atlas | Nóra Varga | 2026-11-15 [Source: projects/atlas.md#0] |
> | Project Atlas Archive | Nóra Váradi | 2027-02-12 [Source: projects/atlas-archive.md#0] |
> | Project Beacon | Réka Kiss | 2027-01-20 [Source: projects/beacon.md#0] |
> | Project Beacon Lab | Péter Varga | 2026-12-15 [Source: projects/beacon-lab.md#0] |
> | Project Bridge | Tamás Fekete | 2026-12-01 [Source: projects/bridge.md#0] |
> | Project Bridge North | Miklós Fekete | 2027-01-11 [Source: projects/bridge-north.md#0] |
>
> A források nem jelölik meg kifejezetten, hogy mely projektek „jóváhagyottak”, ezért ezt a szűrést nem lehet megbízhatóan elvégezni.

Retrieved sources: projects/atlas-archive.md#0, projects/atlas.md#0, projects/beacon-lab.md#0, projects/beacon.md#0, projects/bridge-north.md#0, projects/bridge.md#0.

Source coverage: 100.0% · Time: 7.80 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q10 · global — Melyik beszállító mely projekteken dolgozik? Különítsd el az üzemeltetési és a hardveres feladatokat is!

Expected answer:

> NovaCloud: Atlas API gateway hosting; SafeDesk: Atlas és Beacon Lab riasztásfigyelés; GreenWire: Beacon és Bridge North hálózati eszközök és karbantartás; ClearID Kft.: Bridge személyazonosság-ellenőrzés; DataLoom: Atlas Archive archívumtárolás; ClearID Audit Kft.: Bridge North terminál-hozzáférési audit.

Relevant sources: vendors/novacloud.md, vendors/safedesk.md, vendors/greenwire.md, vendors/clearid.md, vendors/dataloom.md, vendors/clearid-audit.md.

**Vector Standard**

> A rendelkezésre álló források nem neveznek meg beszállítókat, és nem kapcsolják a beszállítókat konkrét projektekhez. A projektfelsorolás csak az érintett területeket sorolja fel: támogatási jegykezelés, munkavállalói beléptetés, irodai hálózat, iratmigráció, raktári betanítás és pénzügyi hálózati tesztkörnyezet. [Source: company.md#0]
>
> Ezért a beszállítók projektjeit, illetve az üzemeltetési és hardveres feladatok közötti különbséget a források alapján nem lehet megállapítani.

Retrieved sources: people/roles.md#3, people/roles.md#4, people/roles.md#0, company.md#0.

Source coverage: 0.0% · Time: 2.79 s · Evidence: Some expected sources missing · 1 model calls, 1 vector searches.

Note: Some expected source documents were not retrieved.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources: people/roles.md#3, vendors/greenwire.md#0, projects/beacon.md#0, projects/atlas-archive.md#0, company.md#0, people/roles.md#0.

Source coverage: 16.7% · Time: 6.59 s · Evidence: Intermediate evidence unverified · 4 model calls, 2 vector searches.

Note: A search step returned no evidence or its extracted answer could not be verified after one retry.

**Graph RAG**

> | Beszállító | Projekt(ek) és feladat |
> |---|---|
> | **ClearID Audit Kft.** | **Project Bridge North** — terminál-hozzáférések auditja; ez felülvizsgálati feladat, nem hardverszállítás. [Source: vendors/clearid-audit.md#0] |
> | **ClearID Kft.** | **Project Bridge** — személyazonosság- és dokumentum-ellenőrzés API-n keresztül; nem hardveres feladat. [Source: vendors/clearid.md#0] |
> | **DataLoom Zrt.** | **Project Atlas Archive** — kezelt archívumtárolás; a szolgáltatás dokumentumok megőrzését és felügyelt visszaállítását is támogatja. [Source: vendors/dataloom.md#0] |
> | **GreenWire Zrt.** | **Project Beacon** és **Project Bridge North** — hálózati kapcsolók és eszközkarbantartás, tehát hardveres feladatok. [Source: vendors/greenwire.md#0] |
> | **NovaCloud Ltd.** | **Project Atlas** — kezelt API-átjáró hosztolása, tanúsítvány-karbantartással; üzemeltetési feladat. [Source: vendors/novacloud.md#0] |
> | **SafeDesk Kft.** | **Project Atlas** és **Project Beacon Lab** — riasztásfigyelés; üzemeltetési feladat. [Source: vendors/safedesk.md#0] |
>
> A GreenWire feladatait sorolom a hardveres kategóriába; a többi felsorolt szolgáltatás nem hardverszállítás, hanem audit, ellenőrzés, tárolás, hosztolás vagy monitorozás.

Retrieved sources: vendors/clearid-audit.md#0, vendors/clearid.md#0, vendors/dataloom.md#0, vendors/greenwire.md#0, vendors/novacloud.md#0, vendors/safedesk.md#0.

Source coverage: 100.0% · Time: 7.13 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q11 · global — Milyen okok álltak a 2026 augusztusa és októbere közötti lezárt incidensek mögött?

Expected answer:

> Beacon: hibás switch firmware; Atlas: hibás gateway routing; Bridge North: betelt helyi nyomtatási kvóta; Bridge: személyazonosság-ellenőrzési időtúllépések; Beacon Lab: megmaradt duplikált riasztási feliratkozás; Atlas Archive: hibás dátumformátum a batch manifestben.

Relevant sources: incidents/beacon.md, incidents/atlas.md, incidents/bridge-north.md, incidents/bridge.md, incidents/beacon-lab.md, incidents/atlas-archive.md.

**Vector Standard**

> A lezárt incidensek okai:
>
> - **2026. augusztus – Project Beacon:** a csere hálózati kapcsoló hibás firmware-e okozta az időszakos hálózati megszakadásokat. [Source: incidents/beacon.md#0]
> - **2026. szeptember – Project Atlas:** a telepítés során bevezetett hibás átjáró-útválasztási szabály okozta az API-kiesést. [Source: incidents/atlas.md#0]
> - **2026. október – Project Bridge:** a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták a bevezetési késéseket. [Source: incidents/bridge.md#0]
> - **2026. október – Project Atlas Archive:** a csomagjegyzék dátumformátuma nem volt kompatibilis az értelmezővel, ezért a dokumentumcsomagot elutasították. [Source: incidents/atlas-archive.md#0]

Retrieved sources: incidents/atlas-archive.md#0, incidents/beacon.md#0, incidents/atlas.md#0, incidents/bridge.md#0.

Source coverage: 66.7% · Time: 3.14 s · Evidence: Some expected sources missing · 1 model calls, 1 vector searches.

Note: Some expected source documents were not retrieved.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources: incidents/bridge.md#0, incidents/beacon.md#0, incidents/atlas-archive.md#0, emails/invoice-allocation.md#3.

Source coverage: 50.0% · Time: 4.47 s · Evidence: Intermediate evidence unverified · 3 model calls, 1 vector searches.

Note: A search step returned no evidence or its extracted answer could not be verified after one retry.

**Graph RAG**

> A 2026 augusztusa és októbere közötti lezárt incidensek okai:
>
> - **Augusztus 25. – Project Beacon:** hibás firmware egy cserehálózati kapcsolón. [Source: incidents/beacon.md#0]
> - **Szeptember 18. – Project Atlas:** telepítés közben bevezetett helytelen átjáró-útválasztási szabály. [Source: incidents/atlas.md#0]
> - **Szeptember 30. – Project Bridge North:** kimerült a helyi nyomtatási sor kvótája. [Source: incidents/bridge-north.md#0]
> - **Október 9. – Project Bridge:** ismétlődő időtúllépések a külső személyazonosság-ellenőrző szolgáltatásban. [Source: incidents/bridge.md#0]
> - **Október 16. – Project Beacon Lab:** egy képzés után bekapcsolva maradt egy duplikált riasztási feliratkozás. [Source: incidents/beacon-lab.md#0]
> - **Október 27. – Project Atlas Archive:** a kötegmanifestummal használt dátumformátum nem volt kompatibilis. [Source: incidents/atlas-archive.md#0]

Retrieved sources: incidents/atlas-archive.md#0, incidents/atlas.md#0, incidents/beacon-lab.md#0, incidents/beacon.md#0, incidents/bridge-north.md#0, incidents/bridge.md#0.

Source coverage: 100.0% · Time: 7.29 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

### Q12 · global — Milyen rendszeres felülvizsgálati és megőrzési határidőket kell betartani a külsős hozzáféréseknél, a beszállítóknál és a projektiratoknál?

Expected answer:

> Külsős fiók: legfeljebb 30 nap, megújítás 5 nappal lejárat előtt. Beszállítói kockázat: évente; szolgáltatási teljesítmény: negyedévente. Bizalmas projektirat: lezárás után 24 hónap; nyilvános oktatási anyag: visszavonás után 12 hónap.

Relevant sources: policies/access.md, policies/vendors.md, policies/data.md.

**Vector Standard**

> A rendelkezésre álló források nem írják le, milyen rendszeres felülvizsgálati határidők vonatkoznak a külsős hozzáférésekre vagy a beszállítókra, illetve meddig kell megőrizni a hozzájuk kapcsolódó iratokat.
>
> A projektiratokra a szabályzat szerint a bizalmas fájlokat a projekt lezárásától számított 24 hónapig kell megőrizni. A megőrzési idő kezdetét az esemény tulajdonosának kell rögzítenie; a dokumentum piszkozatának létrehozási dátuma nem indítja el az időszakot. [Source: policies/data.md#0]

Retrieved sources: people/roles.md#0, policies/data.md#0, projects/beacon.md#0, projects/atlas.md#6.

Source coverage: 33.3% · Time: 3.41 s · Evidence: Some expected sources missing · 1 model calls, 1 vector searches.

Note: Some expected source documents were not retrieved.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources: people/roles.md#0, vendors/clearid-audit.md#0, policies/data.md#0, projects/atlas.md#6.

Source coverage: 33.3% · Time: 4.22 s · Evidence: Intermediate evidence unverified · 3 model calls, 1 vector searches.

Note: A search step returned no evidence or its extracted answer could not be verified after one retry.

**Graph RAG**

> - **Külsős hozzáférések:** Az ideiglenes fiók kezdeti érvényessége legfeljebb **30 nap**. A megújítási kérelmet a lejárat előtt **5 nappal** kell benyújtani. [Source: policies/access.md#0]
> - **Beszállítók:** A beszállítói kockázatot **évente egyszer**, a szolgáltatási teljesítményt **negyedévente** kell felülvizsgálni. [Source: policies/vendors.md#0]
> - **Projektiratok:** A bizalmas projektfájlokat a projekt lezárásától számítva **24 hónapig** kell megőrizni. A megőrzési idő kezdő eseményét rögzíteni kell; a piszkozat létrehozási dátuma nem indítja el az időtartamot. [Source: policies/data.md#0]

Retrieved sources: policies/access.md#0, policies/data.md#0, policies/vendors.md#0.

Source coverage: 100.0% · Time: 6.47 s · Evidence: Expected sources found · 2 model calls, 2 graph queries.

## Missing evidence

- Q02, Vector Standard: Some expected source documents were not retrieved. Missing: policies/access.md.
- Q05, Vector Standard: Some expected source documents were not retrieved. Missing: projects/bridge.md.
- Q02, Vector Multi-step: A search step returned no evidence or its extracted answer could not be verified after one retry.
- Q06, Vector Multi-step: A search step returned no evidence or its extracted answer could not be verified after one retry.
- Q04, Graph RAG: The question is outside the reviewed graph operations. Missing: meetings/atlas-operations.md.

Showing 5 examples from 15 evidence gaps; all question-level details appear above.

# Part 3 · Automatic extraction and local search

The results above are the November 18 historical baseline. Part 3 uses the same 34 synthetic documents, 170 chunks, and 12 seed-only questions. The canonical chunks total 11,393 text tokens under the `o200k_base` tokenizer, with a range of 51–119 and a median of 62. These are chunk text counts. API calls also include prompts and output.

## Extraction quality observations

The shared ten-chunk experiment sample was fixed before the first live extraction. It includes a company overview and planning excerpt, a role list, a project profile, two vendor documents, an incident, a policy, a meeting excerpt, and a training email. The shortest case is the planning excerpt and the longest is the role list.

| Reference | ID | Tokens |
|---|---|---:|
| company.md#0 | ecee9242-95fe-5cf3-b330-88c06f0d54a6 | 78 |
| company.md#4 | 685bce7a-cbc9-5e45-8fdc-e7ac96ddae05 | 51 |
| people/roles.md#4 | 8ae5b055-28b5-5130-b228-bfc04eddf925 | 119 |
| projects/atlas-archive.md#0 | a1a83212-8cba-5a78-94a6-89399de23ddb | 75 |
| vendors/clearid.md#0 | f49ba429-b000-5f15-8a91-79a695200605 | 74 |
| vendors/clearid-audit.md#2 | 79a93598-7699-5f79-bc80-870a3efeb0d5 | 63 |
| incidents/atlas.md#0 | 5c938be3-14ab-59fb-b518-d1ed74b52f71 | 72 |
| policies/data.md#0 | 9a590a5a-70b9-5bdf-9276-b7006e88099f | 60 |
| meetings/atlas-operations.md#1 | 61be5f01-f4b1-5d5e-ae38-cca60fdcf971 | 57 |
| emails/finance-training.md#0 | c261218b-32b7-5305-b2bf-4de250f64892 | 107 |

The initial pilot with `gpt-6-luna` accepted 29 entity mentions and rejected all 12 proposed relationships. The source `company.md#0` contains “HelioWorks Kft. has five departments: IT, HR, Procurement, Finance and Operations.” The model emitted `{"kind":"Company-HAS_DEPARTMENT->Department","start":0,"end":1}` for the IT link. The quote supports the fact, but the model copied the prompt's endpoint notation into a field that requires the relationship type `HAS_DEPARTMENT`. The schema-guided output now constrains the type fields to allowed values. The pilot used 4,606 input tokens, 3,317 output tokens, and 39.04 cumulative seconds in ten calls.

The planning excerpt `company.md#4` is naturally sparse for this schema because it discusses tentative staffing and equipment proposals without named actors or approved links. `meetings/atlas-operations.md#1` describes concrete test and audit steps. The schema has no type for a test request or acceptance checkpoint, so a zero-triplet result can be expected even when the prose contains useful operational information.

## Automatic extraction results

`gpt-6-luna` completed all 170 chunks on the revised schema. There were no malformed structured responses, invalid types, or retries. String properties and endpoint pairs were checked after parsing. Two of 38 proposed triplets failed the exact quotation check. The completed graph retains 36 triplets with literal quotes and source references. The source audit below evaluates semantic support separately. The 170 model responses used 92,143 input and 33,661 output tokens and took 472.43 cumulative API seconds. The estimated uncached model cost is $0.02604.

| Accepted per chunk | Min | Median | Max | Corpus total |
|---|---:|---:|---:|---:|
| Distinct typed entity names | 0 | 0 | 12 | 154 |
| Distinct directed triplets | 0 | 0 | 5 | 36 |
| Distinct relationship types | 0 | 0 | 2 | — |
| Entity names per 1,000 text tokens | 0 | 0 | 153.85 | 13.52 per 1,000 |
| Triplets per 1,000 text tokens | 0 | 0 | 64.10 | 3.16 per 1,000 |

- Entity frequency per chunk before graph-wide resolution — 75 Department, 30 Project, 25 Person, 10 Incident, 6 Policy, 6 Vendor, 2 Company.
- Relation frequency per chunk — 12 WORKS_IN, 6 LEADS, 6 SUPPLIES, 5 HAS_DEPARTMENT, 3 AFFECTS, 3 APPROVES, 1 OWNS_CONTRACT.
- Entity count histogram — 99 chunks had zero, 23 had one, 30 had two, 10 had three, six had four, one had five, and one had twelve.
- Triplet count histogram — 141 chunks had zero, 25 had one, three had two, and one had five. The densest chunk was `company.md#0` with 5 triplets per 78 tokens. `vendors/novacloud.md#0` followed with 2 per 72, and `people/roles.md#2` had 1 per 56. The roles excerpt establishes the named employee and department in a single sentence.

The first rejected relationship in `vendors/greenwire.md#0` (`8cc53d18-2345-52b8-aaee-df8b583d59eb`) was `GreenWire Zrt. → SUPPLIES → Project Bridge North` with proposed quote “GreenWire Zrt. supplies network switches and equipment maintenance for Project Bridge North”. The original reads “GreenWire Zrt. supplies network switches and equipment maintenance for Project Beacon and Project Bridge North.” The model shortened a coordinated statement into a string absent from the chunk. `vendors/safedesk.md#0` (`049e1552-8a0d-5ada-91ac-bf7a192acbc0`) lost the Beacon Lab link for the same reason. An exact quote protects provenance and can still reject a true relationship if the model paraphrases.

`incidents/atlas-archive.md#0` extracted the October manifest rejection and Project Atlas Archive as isolated records in that chunk, despite the heading and sentence “On 2026-10-27, Project Atlas Archive rejected a pilot document batch.” The relationship is expressible as AFFECTS and was missing. `vendors/clearid-audit.md#2` returned no entities even though “Operations confirms the completion date and keeps the original exception reference.” Operations is expressible as a standalone Department, while the confirmation itself falls outside the relationship schema. These source checks distinguish weak coverage, literal quote rejection and legitimate schema sparsity.

## Graph deduplication

| State | Business nodes | Business links | Largest weak component | Isolates | Nodes in exactly one chunk | Entity proof identities | Link proof identities |
|---|---:|---:|---:|---:|---:|---:|---:|
| Before resolution | 154 | 36 | 6 | 87 | 154 | 154 | 36 |
| After resolution | 60 | 31 | 31 | 29 | 40 | 154 | 36 |

Removing 94 repeated mentions and five repeated directed links preserved every distinct proof tuple. The comparison uses the same graph representation with mention IDs before resolution and canonical IDs afterwards. Forty of 60 canonical entities appeared in a single chunk (66.7%), while 29 had degree zero. Finance retained evidence from 19 chunks, HR from 13 and Operations from 12. `Péter Varga → WORKS_IN → Finance` merges the role list and the training email. Twenty canonical entities kept multiple distinct descriptions.

HelioWorks Kft. has the highest business degree, five. Each link records one of the five departments enumerated together in the operating plan. Distinct ClearID and ClearID Audit vendor nodes, all three near-name project pairs, and Nóra Varga and Nóra Váradi remained separate. `ClearID Kft.` represented as Company in the audit vendor document also remained separate from the Vendor record. That is a conservative response to a cross-type mismatch. “Réka” and “Réka Kiss” likewise require evidence beyond name similarity before a merge.

## Schema-guided, free, gleaning and model comparison

Each condition used the fixed ten-chunk sample above. Counts are unique accepted typed mentions and directed assertions within each chunk, summed across the sample. The gleaning pass also received the initial structured records. Cumulative latency sums individual observed API durations. The sample schema calls were reused from the corpus run.

| Condition | Model | Entities | Triplets | Rejected records | Input tokens | Output tokens | API seconds | Est. USD |
|---|---|---:|---:|---:|---:|---:|---:|---:|
| Schema-guided | gpt-6-luna | 29 | 12 | 0 | 5,506 | 3,248 | 40.11 | 0.00217 |
| Free | gpt-6-luna | 120 | 80 | 3 | 3,956 | 15,211 | 100.37 | 0.00800 |
| One gleaning pass | gpt-6-luna | 3 | 0 | 0 | 7,577 | 2,557 | 37.95 | 0.00204 |
| Schema-guided | gpt-4.1-mini | 34 | 14 | 9 | 5,526 | 2,272 | 48.66 | 0.00585 |

Estimates use published standard input and output token rates as checked November 28, 2026. They exclude cache discounts and embedding usage. [Luna pricing](https://developers.openai.com/api/docs/models/gpt-6-luna) · [GPT-4.1 mini pricing](https://developers.openai.com/api/docs/models/gpt-4.1-mini)

- **Schema vs free.** Guided extraction used seven entity and six relation types on the sample. Free extraction used 71 and 59 raw distinct type spellings across accepted records, including inconsistent choices such as `covers` and `COVERS`. It captured real information outside the graph's vocabulary, including Programme Code OP-36, the target date for Atlas Archive and document-retention periods. That information can sometimes be carried in a guided entity description or supporting chunk. The free run also produced a missing endpoint at `vendors/clearid.md#0` and put a literal ellipsis into a quote at `emails/finance-training.md#0`. The 80 free triplets cannot be interpreted as 80 newly discovered correct business relations.
- **Gleaning.** One pass yielded zero new directed facts and three records with entity identities already present on `people/roles.md#4`. New descriptions repeat supported details such as the F-27 cost centre and terminal training. The marginal accepted triplet gain was zero for 10,134 additional model tokens, so the experiment stopped at one pass.
- **Models.** In a source review of all 26 accepted schema-guided triplets on the sample, Luna yielded 11 directly supported links and one plausible but weaker job-affiliation header. GPT-4.1 mini yielded ten directly supported, one weaker header and three unsupported links. The latter assigned an acceptance reviewer and a coordinator to Support from separate sentences and read “Operations confirms the completion date” as approval of an account closure policy. It also extracted the confirmed programme identifier OP-36 as a separate Project and confused ClearID's type with Company, losing the supplier link through endpoint validation. Luna's Atlas Archive project description preserved the actual date and code within the named project, which is more useful as a search description in this example. Structural validation accepted the unsupported links with exact text. The comparison is a ten-chunk audit, with no extrapolation to corpus-wide semantic precision.

## Fresh four-mode evaluation

The four seed-only runs completed November 27, 2026 UTC on the same corpus fingerprint. Coverage is the mean fraction of required source documents retrieved on completed questions. Mean latency uses the same completed runs. The chat-model token totals include planning and verification where those calls exposed usage. The Local Graph RAG vector-search count is the sum of its seven per-label Neo4j index searches for each query. Neo4j query counts include the batched index query and each evidence or expansion query. They exclude readiness checks. Local search executes two readiness reads per question.

| Mode | Finished | Coverage | Local | Multi-hop | Global | Avg. time | Model calls | Vector searches | Neo4j queries | Model input / output tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Vector Standard | 12/12 | 62.5% | 75.0% | 75.0% | 37.5% | 3.12 s | 12 | 12 | 0 | 5,671 / 1,145 |
| Vector Multi-step | 11/12 | 74.2% | 100.0% (3/4) | 91.7% | 37.5% | 6.37 s | 41 | 18 | 0 | 20,540 / 1,990 |
| Reviewed Graph RAG | 12/12 | 91.7% | 75.0% | 100.0% | 100.0% | 4.64 s | 23 | 0 | 22 | 16,290 / 1,930 |
| Local Graph RAG | 12/12 | 66.7% | 50.0% | 87.5% | 62.5% | 2.75 s | 12 | 84 | 60 | 30,218 / 1,655 |

Estimated standard model charges for the recorded usage were $0.00114 for Vector Standard, $0.00305 for the completed Multi-step questions, and $0.00385 for Local Graph RAG. Cache discounts and embeddings are excluded. This Reviewed Graph RAG run recorded combined usage across two differently priced models, so it has no reliable per-model cost estimate. Multi-step Q02 encountered a structured-response validation error in the model client. The failed question has no recorded usage or source coverage. The final local run used the prompt that supplies retrieved excerpts and graph facts as source data separate from system instructions.

### Answer completeness and source support

The review compared all 48 Hungarian answers with expected facts and the retrieved excerpts. **Full** means all expected substantive facts were present and supported in the retrieved material. **Partial** means a relevant, supported answer omitted one or more expected details. A short answer can be correct for the direct question and still be partial against the expanded reference answer. **Incorrect** means a material claim contradicts the expected facts or the source. **Abstained** means no substantive answer to the question, including the unsupported Reviewed Graph RAG case. **Error** means no answer due to execution failure. The review found zero materially incorrect answers. Source support is assessed against the complete retrieved context as well as the answer's citations.

| Question | Vector Standard | Vector Multi-step | Reviewed Graph RAG | Local Graph RAG |
|---|---|---|---|---|
| Q01 · Project lead and start | Full | Full | Full | Full |
| Q02 · Temporary access | Abstained | Error | Full | Abstained |
| Q03 · Onboarding incident | Full | Full | Full | Full |
| Q04 · Rollback allowance | Partial | Full | Abstained | Abstained |
| Q05 · Supplier → leader department | Abstained | Full | Partial | Full |
| Q06 · Storage supplier → leader | Full | Abstained | Full | Full |
| Q07 · Incident → project suppliers | Abstained | Abstained | Full | Full |
| Q08 · Archive programme leader → department | Full | Full | Full | Full |
| Q09 · Projects, leads and dates | Partial | Abstained | Full | Partial |
| Q10 · Supplier assignments | Abstained | Abstained | Full | Partial |
| Q11 · Closed incident causes | Partial | Abstained | Full | Partial |
| Q12 · Review and retention terms | Partial | Abstained | Partial | Partial |
| **Full / Partial / Abstained / Error** | **4 / 4 / 4 / 0** | **5 / 0 / 6 / 1** | **9 / 2 / 1 / 0** | **6 / 4 / 2 / 0** |

| Full answers per category | Vector Standard | Vector Multi-step | Reviewed Graph RAG | Local Graph RAG |
|---|---:|---:|---:|---:|
| Local | 2/4 | 3/4 | 3/4 | 2/4 |
| Multi-hop | 2/4 | 2/4 | 3/4 | 4/4 |
| Global | 0/4 | 0/4 | 3/4 | 0/4 |

Q04's standard answer gave the correct 35 minutes but skipped the timing boundaries. The Multi-step answer included those details. The local answer appropriately withheld the duration, although its citation points to an unrelated September incident. Q09 was assessed on the expected project, lead and date list. The reviewed and local answers both qualified the approval status because the retrieved excerpts did not establish it. On Q12 the reviewed graph retrieved every gold document but omitted the 12-month training material rule. The local mode covered that rule but omitted the temporary access terms. These cases separate answer content, support and source coverage.

### Multi-hop findings

- **Q05.** Local Graph RAG included `ClearID Kft. → SUPPLIES → Project Bridge ← LEADS ← Tamás Fekete → WORKS_IN → HR` and named all four with three citations. Multi-step returned the same full chain. The reviewed answer gave the correct person and department and left the project name implicit. The local graph kept ClearID Audit and Bridge North distinct despite retrieving both as nearby candidates.
- **Q06.** The path `DataLoom Zrt. → SUPPLIES → Project Atlas Archive ← LEADS ← Nóra Váradi` gave the local answer with both sources. Vector Standard also answered correctly. Multi-step retrieved both expected sources and then abstained when intermediate evidence verification failed.
- **Q07.** The incident's `AFFECTS` link to Project Atlas and two incoming `SUPPLIES` links supplied the two requested vendors and their services to both graph modes. Both vector runs abstained. The local context included the independently quoted incident and both vendor sources.
- **Q08.** Local search gave the same correct leader and department through `LEADS` and `WORKS_IN`. It used the Operations signature in `emails/archive-capacity.md#0` and the project profile, yielding 50% gold source coverage because the gold list expects `people/roles.md`. Both vector modes also answered correctly. This is a correct alternate-source answer, rather than a failure to connect the two facts.

Local Graph RAG outperformed Vector Standard on multi-hop coverage (87.5% versus 75.0%) and global coverage (62.5% versus 37.5%). It retrieved fewer expected local documents (50.0% versus 75.0%). The reviewed graph still covered all global gold sources. Local Q02 and Q04 had unused context space and no required excerpt in the final context. Q09–Q10 reached the token budget. Some broader omissions also reflect missing links, including the two rejected supplier quotes.

## Context budget experiments

All 12 questions were repeated using the same batched question embeddings across the local control and two variants. One setting changed per variant. Graph hops stayed at three and all runs used the same corpus and model settings. Each condition finished 12/12 questions. Candidate and validated-ranked counts were equal in these runs. The controlled run uses a separate batch of embeddings from the four-mode comparison above.

| top_k / context cap | Anchors | Candidate / ranked nodes | Candidate / ranked edges | Context nodes | Context edges | Context tokens | top_k capped | Token-capped | Coverage | Model input / output tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| 4 / 3,000 | 4 | 19.33 | 18.42 | 18.83 | 17.83 | 2,446 | 12/12 | 2/12 | 75.0% | 30,683 / 1,529 |
| 8 / 3,000 | 8 | 27.00 | 26.17 | 22.75 | 20.58 | 2,967 | 12/12 | 11/12 | 79.2% | 36,941 / 1,691 |
| 4 / 6,000 | 4 | 19.33 | 18.42 | 19.33 | 18.42 | 2,545 | 12/12 | 0/12 | 77.8% | 31,877 / 1,694 |

Graph sizes and context tokens are means. The top_k flag indicates an additional candidate beyond the selected anchors. The token flag indicates at least one ranked item excluded for size. Mean latencies were 1.72 s, 1.74 s and 1.82 s respectively, excluding the reused query embedding batch. Estimated model costs were $0.00383, $0.00454 and $0.00403 across the 12 answers.

- **Only top_k increased.** Q08 added `people/roles.md#1` and reached full document coverage, while the answer still used the email as its employment source. Q11 gained `incidents/beacon-lab.md#0` and `incidents/bridge-north.md#0`, answering five causes. Ranking competition displaced two desired project sources in Q09 and `vendors/dataloom.md#0` in Q10. More anchors can consume the same token budget earlier.
- **Only the token cap increased.** Q10 retained the same 28 candidate nodes and 28 candidate edges. The context grew from 2,991 to 3,868 tokens, adding `vendors/greenwire.md#0` and `vendors/safedesk.md#0`. The answer gained the GreenWire hardware assignments and SafeDesk monitoring, even though one link for each supplier had been rejected during extraction. Their accepted evidence chunks contain both supported projects. Q09 took 317 more context tokens without recovering the absent Project Atlas source.
- **Limits of attribution.** An initial sensitivity run that repeatedly requested question embeddings returned different upstream candidates for Q02 and Q11 even in its budget-only comparison. The controlled run reused fixed vectors and produced identical upstream counts in its two budget conditions. Q04 still did not retrieve the rehearsal excerpt, even though the extractor accepted Project Atlas in that chunk. The project had other proofs and selecting one supporting chunk per fact can leave the meeting excerpt out.

The benchmark CLI writes the complete fresh answer texts, source references, model usage, timing and used subgraphs to a separate export.

## Final Docker Compose evaluation

On November 28, 2026 UTC the four modes ran sequentially through the Next.js proxy and FastAPI against the Compose databases. Each run used the same 12 questions and seed fingerprint. The reviewed graph and the 60-entity, 31-link automatic graph were ready. The automatic graph reused the validated extraction results for all 170 chunks. The fresh run leaves both historical comparisons and the separate context experiments above intact.

| Mode | Finished | Source coverage | Local | Multi-hop | Global | Mean time | Model calls | Vector searches | Neo4j queries | Model input / output tokens |
|---|---:|---:|---:|---:|---:|---:|---:|---:|---:|---:|
| Vector Standard | 12/12 | 62.5% | 75.0% | 75.0% | 37.5% | 2.37 s | 12 | 12 | 0 | 5,671 / 1,232 |
| Vector Multi-step | 12/12 | 70.8% | 100.0% | 66.7% | 45.8% | 5.18 s | 46 | 20 | 0 | 22,684 / 2,433 |
| Reviewed Graph RAG | 12/12 | 91.7% | 75.0% | 100.0% | 100.0% | 4.12 s | 23 | 0 | 22 | 16,290 / 2,009 |
| Local Graph RAG | 12/12 | 66.7% | 50.0% | 87.5% | 62.5% | 2.28 s | 12 | 84 | 60 | 30,218 / 1,603 |

The 84 Local Graph RAG searches count seven Neo4j label-index searches per question. The 60 Neo4j queries count the batched retrieval and its expansion and evidence reads, excluding readiness reads. The estimated uncached chat-model charges are $0.00118 for Standard, $0.00348 for Multi-step and $0.00382 for Local Graph RAG. Reviewed Graph RAG uses two differently priced models and this artifact records aggregate usage without the split. These estimates exclude embeddings and discounts. [GPT-6 Luna Standard pricing](https://developers.openai.com/api/docs/models/gpt-6-luna)

The answer audit uses the same expanded reference facts and source-support checks as the earlier comparison. **Partial** includes a correct but implicit or omitted link in a multi-hop answer. Every returned reference and snippet matched its seed chunk, and every cited reference was returned for the corresponding answer. Correctly attached citations can still accompany an incomplete answer.

| Question | Standard | Multi-step | Reviewed Graph | Local Graph |
|---|---|---|---|---|
| Q01 · Project lead and date | Full | Full | Full | Full |
| Q02 · Temporary access | Abstained | Abstained | Full | Abstained |
| Q03 · Onboarding incident | Full | Full | Full | Full |
| Q04 · Rollback allowance | Full | Full | Abstained | Abstained |
| Q05 · Supplier, project and department | Abstained | Abstained | Partial | Partial |
| Q06 · Storage supplier and project lead | Full | Full | Partial | Full |
| Q07 · API incident and suppliers | Abstained | Abstained | Full | Full |
| Q08 · Archive lead and department | Full | Full | Full | Full |
| Q09 · Project list and leads | Partial | Partial | Full | Partial |
| Q10 · Suppliers and project assignments | Abstained | Abstained | Full | Partial |
| Q11 · Incident causes | Partial | Abstained | Full | Partial |
| Q12 · Review and retention terms | Incorrect | Abstained | Partial | Partial |
| **Full / Partial / Abstained / Incorrect / Error** | **5 / 2 / 4 / 1 / 0** | **5 / 1 / 6 / 0 / 0** | **8 / 3 / 1 / 0 / 0** | **5 / 5 / 2 / 0 / 0** |

Full answers by category (local / multi-hop / global) were **3 / 2 / 0** for Standard, **3 / 2 / 0** for Multi-step, **3 / 2 / 3** for Reviewed Graph, and **2 / 3 / 0** for Local Graph, out of four questions per category.

- **Q02.** Multi-step returned `insufficient` after four model calls and two vector searches. Its context included `policies/access.md#0`, so full source coverage did not produce a verified intermediate answer. The earlier structured-response error did not recur. Reviewed Graph delivered both access deadlines.
- **Q04.** Both vector modes explained the 35-minute allowance and its start and end conditions. The reviewed template could not answer and the local context did not contain the rehearsal excerpt.
- **Q05–Q08.** Local search returned the correct direct answer on all four multi-hop questions. Q05 gave Project Bridge, Tamás Fekete and HR, leaving the ClearID assignment implicit despite retrieving all three links. In Q06 it used the DataLoom supply and Nóra Váradi lead links explicitly. Q07 connected the API incident to Project Atlas and both supplier roles. Q08's correct Operations answer used the alternate source `emails/archive-capacity.md#0`, again yielding 50% reference-document coverage.
- **Q09–Q12.** Local Q09 and Q10 reached the context cap at 2,992 and 2,991 tokens. Local Q11 covered three of six incidents with token headroom. Reviewed Graph gave the complete project, supplier and incident lists. For Q12 the reviewed answer omitted the 12-month training-material rule despite full source coverage, while the local answer included it but missed the temporary-access terms. Standard incorrectly described the 24-month rule as the only retention period in its retrieved excerpt.

<details>
<summary>Final answers and retrieved sources</summary>

### Q01 — Ki vezeti a Project Atlas Archive programot, és melyik napra tervezik az indulását?

**Vector Standard**

> A Project Atlas Archive programot Nóra Váradi vezeti, és az indulását 2027. február 12-re tervezik. [Source: projects/atlas-archive.md#0]

Retrieved sources — projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, meetings/atlas-operations.md#0.

**Vector Multi-step**

> A Project Atlas Archive programot Nóra Váradi vezeti, tervezett indulása 2027. február 12. [Source: projects/atlas-archive.md#0]

Retrieved sources — projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, vendors/safedesk.md#0, people/roles.md#3, people/roles.md#0.

**Reviewed Graph RAG**

> A Project Atlas Archive programot Nóra Váradi vezeti, a tervezett indulás dátuma 2027. február 12. [Source: projects/atlas-archive.md#0]

Retrieved sources — projects/atlas-archive.md#0.

**Local Graph RAG**

> A Project Atlas Archive programot Nóra Váradi vezeti; a tervezett indulás dátuma 2027. február 12. [Source: projects/atlas-archive.md#0]

Retrieved sources — incidents/atlas.md#0, incidents/atlas-archive.md#0, projects/atlas-archive.md#0, vendors/dataloom.md#0, vendors/safedesk.md#0, vendors/novacloud.md#0, projects/atlas.md#0, emails/archive-capacity.md#0, emails/atlas-window.md#0, emails/north-rota.md#0, company.md#0, policies/access.md#0, policies/vendors.md#0, people/roles.md#2, projects/bridge-north.md#0.

### Q02 — Hány napra engedélyezhető először egy ideiglenes külsős fiók, és mennyivel a lejárat előtt kell kérni a megújítását?

**Vector Standard**

> A megadott források nem tartalmaznak információt arról, hogy hány napra engedélyezhető először egy ideiglenes külsős fiók, vagy mennyivel a lejárat előtt kell kérni a megújítását.

Retrieved sources — vendors/novacloud.md#2, projects/beacon.md#0, projects/atlas.md#3, projects/atlas.md#4.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources — vendors/clearid.md#0, policies/access.md#0, projects/beacon-lab.md#0, projects/bridge.md#0, projects/beacon.md#0, vendors/greenwire.md#3, projects/beacon.md#5, vendors/novacloud.md#2.

**Reviewed Graph RAG**

> Az ideiglenes külsős fiók kezdetben legfeljebb 30 napra engedélyezhető. A megújítást a lejárat előtt 5 nappal kell kérni. [Source: policies/access.md#0]

Retrieved sources — policies/access.md#0.

**Local Graph RAG**

> A rendelkezésre álló források nem tartalmaznak információt arról, hogy először hány napra engedélyezhető ideiglenes külsős fiók, vagy mennyivel a lejárat előtt kell kérni a megújítását.

Retrieved sources — vendors/clearid-audit.md#0, incidents/beacon.md#0, incidents/bridge.md#0, meetings/beacon-acceptance.md#3, vendors/greenwire.md#0, projects/beacon.md#0, projects/bridge.md#0, vendors/clearid.md#0, projects/bridge-north.md#0, incidents/bridge-north.md#0, people/roles.md#2, people/roles.md#1, emails/north-rota.md#0, company.md#0, policies/vendors.md#0, vendors/novacloud.md#0.

### Q03 — Mi okozta a Project Bridge 2026. október 9-i onboarding elakadását, és hány jelentkezést érintett?

**Vector Standard**

> Az elakadást a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták, és 18 jelentkezést érintett. [Source: incidents/bridge.md#0]

Retrieved sources — incidents/bridge.md#0, projects/bridge.md#0, projects/bridge-north.md#0, vendors/clearid.md#0.

**Vector Multi-step**

> Az elakadást a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták, és 18 jelentkezést érintett. [Source: incidents/bridge.md#0]

Retrieved sources — incidents/bridge.md#0, projects/bridge.md#0, projects/bridge-north.md#0, incidents/bridge-north.md#0, projects/bridge.md#6, vendors/clearid.md#1, incidents/bridge.md#2.

**Reviewed Graph RAG**

> Az elakadást a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták, és 18 jelentkezést érintett. [Source: incidents/bridge.md#0]

Retrieved sources — incidents/bridge.md#0.

**Local Graph RAG**

> A Project Bridge onboarding elakadását a külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései okozták. Az incidens 18 jelentkezést érintett. [Source: incidents/bridge.md#0]

Retrieved sources — incidents/bridge.md#0, projects/bridge.md#0, incidents/bridge-north.md#0, vendors/clearid-audit.md#0, vendors/clearid.md#0, projects/bridge-north.md#0, people/roles.md#1, emails/north-rota.md#0, company.md#0, emails/archive-capacity.md#0.

### Q04 — Mennyi időt engedélyeztek a Project Atlas visszaállítására a 2026. október 22-i üzemeltetési próbán?

**Vector Standard**

> A 2026. október 22-i üzemeltetési próbán 35 percet engedélyeztek a visszaállításra. Az idő a visszaállítás elrendelésétől addig tart, amíg a régi belépési pont új kérést nem fogad; az auditvárólista egyeztetése külön időként szerepel. [Source: meetings/atlas-operations.md#0]

Retrieved sources — projects/atlas-archive.md#0, projects/atlas.md#0, meetings/atlas-operations.md#0, vendors/dataloom.md#0.

**Vector Multi-step**

> A visszaállításra 35 percet engedélyeztek. Ez az idő attól indul, amikor az ügyeletes mérnök elrendeli a visszaállítást, és addig tart, amíg a régi belépési pont új kérést fogad; az auditvárólista egyeztetése külön időként szerepel. [Source: meetings/atlas-operations.md#0]

Retrieved sources — projects/atlas.md#0, projects/atlas-archive.md#0, meetings/atlas-operations.md#0, vendors/dataloom.md#0.

**Reviewed Graph RAG**

> A gráfos keresés ezt a kérdést még nem támogatja. Projektekre, vezetőikre, részlegekre, beszállítókra, incidensekre és az ideiglenes fiókokra lehet rákérdezni.

Retrieved sources — none.

**Local Graph RAG**

> A források nem tartalmaznak információt a Project Atlas 2026. október 22-i üzemeltetési próbájáról vagy a visszaállításra engedélyezett időről. Nem állapítható meg, mennyi időt engedélyeztek.

Retrieved sources — incidents/atlas.md#0, incidents/atlas-archive.md#0, vendors/dataloom.md#0, incidents/beacon.md#0, vendors/safedesk.md#0, vendors/novacloud.md#0, projects/atlas.md#0, projects/atlas-archive.md#0, vendors/greenwire.md#0, projects/beacon.md#0, emails/atlas-window.md#0, emails/archive-capacity.md#0, people/roles.md#2, policies/access.md#0, company.md#0, policies/vendors.md#0, emails/north-rota.md#0.

### Q05 — Melyik részlegen dolgozik a ClearID Kft. által támogatott projekt vezetője?

**Vector Standard**

> A források nem nevezik meg a Project Bridge vezetőjét, ezért nem állapítható meg, melyik részlegen dolgozik. [Source: vendors/clearid.md#0]

Retrieved sources — vendors/clearid.md#0, vendors/clearid-audit.md#0, people/roles.md#3, people/roles.md#4.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources — vendors/clearid.md#0, vendors/clearid-audit.md#0, vendors/safedesk.md#0, projects/atlas.md#0.

**Reviewed Graph RAG**

> A projekt vezetője, Tamás Fekete, a HR-részlegen dolgozik. [Source: people/roles.md#1]

Retrieved sources — people/roles.md#1, projects/bridge.md#0, vendors/clearid.md#0.

**Local Graph RAG**

> A Project Bridge vezetője Tamás Fekete, aki a HR-en dolgozik. [Source: projects/bridge.md#0; people/roles.md#1]

Retrieved sources — vendors/clearid-audit.md#0, vendors/clearid.md#0, meetings/bridge-launch.md#0, projects/bridge.md#0, people/roles.md#1, incidents/bridge.md#0, projects/bridge-north.md#0, incidents/bridge-north.md#0, company.md#0, emails/north-rota.md#0.

### Q06 — Ki vezeti a DataLoom adattárolási szolgáltatását használó projektet?

**Vector Standard**

> A DataLoom szolgáltatását használó Atlas Archive projektet Nóra Váradi vezeti. [Source: projects/atlas-archive.md#0]

Retrieved sources — vendors/dataloom.md#0, projects/atlas-archive.md#0, projects/atlas.md#0, people/roles.md#3.

**Vector Multi-step**

> A DataLoom szolgáltatását használó Project Atlas Archive-ot Nóra Váradi vezeti. [Source: projects/atlas-archive.md#0]

Retrieved sources — vendors/dataloom.md#0, projects/atlas-archive.md#0, projects/atlas.md#0, people/roles.md#3, vendors/novacloud.md#0.

**Reviewed Graph RAG**

> A DataLoom adattárolási szolgáltatását használó projektet Nóra Váradi vezeti. [Source: projects/atlas-archive.md#0]

Retrieved sources — projects/atlas-archive.md#0, vendors/dataloom.md#0.

**Local Graph RAG**

> Nóra Váradi vezeti a Project Atlas Archive-ot, amely a DataLoom Zrt. adattárolási szolgáltatását használja. [Source: projects/atlas-archive.md#0] [Source: vendors/dataloom.md#0]

Retrieved sources — vendors/dataloom.md#0, emails/invoice-allocation.md#0, vendors/clearid.md#0, vendors/safedesk.md#0, projects/atlas-archive.md#0, emails/archive-capacity.md#0, policies/data.md#0, company.md#0, emails/finance-training.md#0, projects/bridge.md#0, incidents/bridge.md#0, incidents/atlas.md#0, vendors/novacloud.md#0, projects/atlas.md#0, projects/beacon-lab.md#0, people/roles.md#1, emails/atlas-window.md#0.

### Q07 — Mely beszállítók szolgáltatásait használja a 2026. szeptember 18-i API-incidens projektje, és mi a feladatuk?

**Vector Standard**

> A források nem neveznek meg beszállítókat, ezért nem áll rendelkezésre elég információ annak megállapításához, hogy mely beszállítók szolgáltatásait használta az incidens projektje, és mi volt a feladatuk. A leírás szerint az Atlas API-kiesését egy telepítéskor bevezetett hibás átjáró-útválasztási szabály okozta, de beszállítói szerepkörökről nem esik szó. [Source: incidents/atlas.md#0]

Retrieved sources — projects/atlas.md#0, incidents/atlas.md#0, projects/atlas-archive.md#0, projects/beacon.md#0.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources — incidents/atlas.md#0, incidents/atlas-archive.md#0, incidents/bridge.md#0, projects/atlas.md#0.

**Reviewed Graph RAG**

> A Project Atlas a következő beszállítók szolgáltatásait használja:
>
> - **SafeDesk Kft.** – riasztásfigyelést biztosít. [Source: vendors/safedesk.md#0]
> - **NovaCloud Ltd.** – a menedzselt API-átjáró üzemeltetését végzi. [Source: vendors/novacloud.md#0]

Retrieved sources — incidents/atlas.md#0, vendors/novacloud.md#0, vendors/safedesk.md#0.

**Local Graph RAG**

> A 2026. szeptember 18-i API-incidens a Project Atlas projektet érintette. [Source: incidents/atlas.md#0] A projekthez két beszállító szolgáltatásai kapcsolódnak:
>
> - **SafeDesk Kft.** – riasztásfigyelést biztosít a Project Atlas számára. [Source: vendors/safedesk.md#0]
> - **NovaCloud Ltd.** – a Project Atlas menedzselt API-átjárójának tárhelyét biztosítja; a szolgáltatás az átjárókörnyezetet, a tanúsítványok karbantartását és az üzembe helyezési időszakok alatti kijelölt eszkalációs útvonalat is magában foglalja. [Source: vendors/novacloud.md#0]

Retrieved sources — incidents/atlas.md#0, incidents/beacon.md#0, vendors/clearid-audit.md#0, vendors/safedesk.md#0, vendors/novacloud.md#0, projects/atlas.md#0, vendors/greenwire.md#0, projects/beacon.md#0, emails/atlas-window.md#0, people/roles.md#2, projects/bridge-north.md#0, incidents/bridge-north.md#0, policies/access.md#0, company.md#0, policies/vendors.md#0, emails/north-rota.md#0.

### Q08 — Melyik részlegen dolgozik a Project Atlas Archive vezetője?

**Vector Standard**

> A Project Atlas Archive vezetője, Nóra Váradi az Operations részlegen dolgozik. [Source: people/roles.md#3]

Retrieved sources — projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, people/roles.md#3.

**Vector Multi-step**

> A Project Atlas Archive vezetője, Nóra Váradi az Operations (Üzemeltetés) részlegen dolgozik. [Source: people/roles.md#3]

Retrieved sources — projects/atlas-archive.md#0, projects/atlas.md#0, vendors/dataloom.md#0, vendors/safedesk.md#0, people/roles.md#3, people/roles.md#0, people/roles.md#4, emails/atlas-window.md#0.

**Reviewed Graph RAG**

> Nóra Váradi, a Project Atlas Archive vezetője az Operations részlegen dolgozik. [Source: people/roles.md#3]

Retrieved sources — people/roles.md#3, projects/atlas-archive.md#0.

**Local Graph RAG**

> A Project Atlas Archive vezetője, Nóra Váradi az Operations részlegen dolgozik. [Source: emails/archive-capacity.md#0]

Retrieved sources — emails/archive-capacity.md#0, projects/atlas-archive.md#0, vendors/dataloom.md#0, emails/atlas-window.md#0, projects/atlas.md#0, emails/north-rota.md#0, company.md#0, vendors/safedesk.md#0, policies/access.md#0, incidents/atlas.md#0, vendors/novacloud.md#0, projects/bridge-north.md#0.

### Q09 — Sorold fel a jóváhagyott projekteket a vezetőjükkel és a tervezett indulási dátumukkal!

**Vector Standard**

> A források nem tartalmazzák, mely projektek jóváhagyottak, ezért ezt nem tudom megbízhatóan megállapítani. A felsorolt projektek vezetői és tervezett indulási dátumai:
>
> - **Project Beacon** — Réka Kiss; 2027. január 20. [Source: projects/beacon.md#0]
> - **Project Atlas** — Nóra Varga; 2026. november 15. [Source: projects/atlas.md#0]
> - **Project Atlas Archive** — Nóra Váradi; 2027. február 12. [Source: projects/atlas-archive.md#0]

Retrieved sources — projects/beacon.md#0, projects/atlas.md#0, people/roles.md#3, projects/atlas-archive.md#0.

**Vector Multi-step**

> A források nem adnak meg teljes listát a jóváhagyott projektekről, ezért csak a projektdokumentumokban szereplő neveket és tervezett indulási dátumokat tudom felsorolni:
>
> - **Project Beacon** — Réka Kiss; **2027. január 20.** A projekt pénzügyi elfogadása feltételes, tehát a forrás nem igazolja, hogy teljes körűen jóváhagyott. [Source: projects/beacon.md#0] [Source: meetings/beacon-acceptance.md#0]
> - **Project Atlas** — Nóra Varga; **2026. november 15.** [Source: projects/atlas.md#0]
> - **Project Beacon Lab** — Péter Varga; **2026. december 15.** [Source: projects/beacon-lab.md#0]
> - **Project Bridge** — Tamás Fekete; **2026. december 1.** [Source: projects/bridge.md#0]
>
> A források az Atlas, Beacon Lab és Bridge esetében sem közlik kifejezetten, hogy a projekt jóváhagyott-e.

Retrieved sources — meetings/beacon-acceptance.md#0, projects/beacon.md#0, projects/atlas.md#0, people/roles.md#3, projects/beacon-lab.md#0, vendors/greenwire.md#0, people/roles.md#2, projects/bridge.md#0.

**Reviewed Graph RAG**

> | Projekt | Vezető | Tervezett indulás |
> |---|---|---|
> | Project Atlas | Nóra Varga | 2026-11-15 [Source: projects/atlas.md#0] |
> | Project Atlas Archive | Nóra Váradi | 2027-02-12 [Source: projects/atlas-archive.md#0] |
> | Project Beacon | Réka Kiss | 2027-01-20 [Source: projects/beacon.md#0] |
> | Project Beacon Lab | Péter Varga | 2026-12-15 [Source: projects/beacon-lab.md#0] |
> | Project Bridge | Tamás Fekete | 2026-12-01 [Source: projects/bridge.md#0] |
> | Project Bridge North | Miklós Fekete | 2027-01-11 [Source: projects/bridge-north.md#0] |
>
> A források csak a Project Atlas és a Project Bridge esetében nevezik kifejezetten jóváhagyottnak a hatókört; a többi projekt jóváhagyási státuszáról nincs elegendő információ.

Retrieved sources — projects/atlas-archive.md#0, projects/atlas.md#0, projects/beacon-lab.md#0, projects/beacon.md#0, projects/bridge-north.md#0, projects/bridge.md#0.

**Local Graph RAG**

> A forrásokban szereplő projektek vezetői és tervezett indulási dátumai:
>
> - **Project Atlas Archive** — Nóra Váradi — **2027. február 12.** [Source: projects/atlas-archive.md#0]
> - **Project Beacon** — Réka Kiss — **2027. január 20.** [Source: projects/beacon.md#0]
> - **Project Bridge** — Tamás Fekete — **2026. december 1.** [Source: projects/bridge.md#0]
> - **Project Beacon Lab** — Péter Varga — **2026. december 15.** [Source: projects/beacon-lab.md#0]
> - **Project Bridge North** — Miklós Fekete — **2027. január 11.** [Source: projects/bridge-north.md#0]
>
> A források nem jelölik kifejezetten ezeket „jóváhagyott projekteknek”; a felsorolás a projektleírásokban megadott vezetőket és célzott indulási dátumokat tartalmazza.

Retrieved sources — emails/invoice-allocation.md#0, emails/archive-capacity.md#0, incidents/beacon.md#0, meetings/bridge-launch.md#0, projects/atlas-archive.md#0, vendors/greenwire.md#0, projects/beacon.md#0, projects/bridge.md#0, people/roles.md#1, policies/data.md#0, company.md#0, emails/finance-training.md#0, emails/north-rota.md#0, vendors/dataloom.md#0, people/roles.md#2, vendors/clearid.md#0, incidents/bridge.md#0, projects/beacon-lab.md#0, projects/bridge-north.md#0.

### Q10 — Melyik beszállító mely projekteken dolgozik? Különítsd el az üzemeltetési és a hardveres feladatokat is!

**Vector Standard**

> A források nem neveznek meg beszállítókat, és nem rendelik a projekteket beszállítókhoz. Az üzemeltetési és hardveres feladatok szerinti bontáshoz sincs elegendő információ. A rendelkezésre álló leírás csak a vállalat beruházási programjában szereplő területeket sorolja fel: támogatási jegykezelés, beléptetés, irodai hálózat, iratarchiválás, raktári beléptetés és pénzügyi hálózati tesztkörnyezet. [Source: company.md#0]

Retrieved sources — people/roles.md#3, people/roles.md#4, people/roles.md#0, company.md#0.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources — vendors/greenwire.md#0, people/roles.md#3, projects/beacon.md#0, projects/bridge.md#0, company.md#2, company.md#0, people/roles.md#4.

**Reviewed Graph RAG**

> | Beszállító | Projekt(ek) | Feladat |
> |---|---|---|
> | **ClearID Audit Kft.** | Project Bridge North | Üzemeltetési jellegű: felügyelt raktári hozzáférések auditja. [Source: vendors/clearid-audit.md#0] |
> | **ClearID Kft.** | Project Bridge | Személyazonosság- és okmányellenőrzés API-n keresztül. [Source: vendors/clearid.md#0] |
> | **DataLoom Zrt.** | Project Atlas Archive | Üzemeltetési jellegű: kezelt archívumtárolás és felügyelt visszaállítás. [Source: vendors/dataloom.md#0] |
> | **GreenWire Zrt.** | Project Beacon; Project Bridge North | **Hardveres feladatok:** hálózati kapcsolók szállítása és eszközkarbantartás. [Source: vendors/greenwire.md#0] |
> | **NovaCloud Ltd.** | Project Atlas | Üzemeltetési jellegű: kezelt API-átjáró hosztolása, tanúsítvány-karbantartással. [Source: vendors/novacloud.md#0] |
> | **SafeDesk Kft.** | Project Atlas; Project Beacon Lab | Üzemeltetési jellegű: riasztások felügyelete; a két projekthez tartozó szolgáltatási sor külön van választva. [Source: vendors/safedesk.md#0] |
>
> A forrás a GreenWire feladatainál egyértelműen hardveres eszközöket nevez meg; a többi felsorolt szolgáltatás üzemeltetési vagy szolgáltatásnyújtási jellegű.

Retrieved sources — vendors/clearid-audit.md#0, vendors/clearid.md#0, vendors/dataloom.md#0, vendors/greenwire.md#0, vendors/novacloud.md#0, vendors/safedesk.md#0.

**Local Graph RAG**

> A megadott részletek alapján:
>
> - **Üzemeltetési / szolgáltatási feladatok**
>   - **NovaCloud Ltd.** — *Project Atlas*: menedzselt API-gateway-tárhelyet biztosít. [Source: vendors/novacloud.md#0]
>   - **DataLoom Zrt.** — *Project Atlas Archive*: menedzselt archívtárhelyet biztosít. [Source: vendors/dataloom.md#0]
>   - **ClearID Audit Kft.** — *Project Bridge North*: felügyelt raktári hozzáférések terminál-auditját végzi. [Source: vendors/clearid-audit.md#0]
>
> - **Hardveres feladatok**
>   - A források nem neveznek meg beszállítót, aki a **Project Beacon** irodai hálózatmegújításának hardveres munkáit végezné. A projekt az irodai switchek cseréjét és a berendezések leltározását is magában foglalja, de ezekhez nincs megadva beszállító. [Source: projects/beacon.md#0]
>
> A megadott részletek nem tartalmaznak további beszállító–projekt kapcsolatot.

Retrieved sources — company.md#0, emails/north-rota.md#0, emails/invoice-allocation.md#0, emails/archive-capacity.md#0, projects/bridge-north.md#0, policies/vendors.md#0, vendors/novacloud.md#0, people/roles.md#2, projects/atlas-archive.md#0, incidents/bridge-north.md#0, vendors/clearid-audit.md#0, policies/data.md#0, emails/finance-training.md#0, projects/beacon.md#0, people/roles.md#1, policies/access.md#0, vendors/dataloom.md#0, projects/beacon-lab.md#0.

### Q11 — Milyen okok álltak a 2026 augusztusa és októbere közötti lezárt incidensek mögött?

**Vector Standard**

> A 2026 augusztusa és októbere közötti lezárt incidensek okai:
>
> - **2026. augusztus — Project Beacon:** Egy csereként beszerelt hálózati switch hibás firmware-e okozta az időszakos hálózati kieséseket. [Source: incidents/beacon.md#0]
> - **2026. szeptember — Project Atlas:** A telepítés során bevezetett hibás átjáró-útválasztási szabály okozta az API-kiesést. [Source: incidents/atlas.md#0]
> - **2026. október — Project Bridge:** A külső személyazonosság-ellenőrző szolgáltatás ismétlődő időtúllépései késleltették a beléptetést. [Source: incidents/bridge.md#0]
> - **2026. október — Project Atlas Archive:** A dokumentumcsomag jegyzékében használt, az elemző által nem támogatott dátumformátum miatt a csomagot elutasították. [Source: incidents/atlas-archive.md#0]

Retrieved sources — incidents/atlas-archive.md#0, incidents/beacon.md#0, incidents/atlas.md#0, incidents/bridge.md#0.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources — incidents/atlas-archive.md#0, incidents/bridge.md#0, incidents/beacon.md#0, incidents/atlas.md#0.

**Reviewed Graph RAG**

> A 2026 augusztusa és októbere közötti lezárt incidensek okai:
>
> - **2026. augusztus 25. – Project Beacon:** hibás firmware egy cserehálózati kapcsolón. [Source: incidents/beacon.md#0]
> - **2026. szeptember 18. – Project Atlas:** telepítéskor bevezetett hibás átjáró-útválasztási szabály. [Source: incidents/atlas.md#0]
> - **2026. szeptember 30. – Project Bridge North:** kimerült a helyi nyomtatási sor kvótája. [Source: incidents/bridge-north.md#0]
> - **2026. október 9. – Project Bridge:** ismétlődő időtúllépések a külső személyazonosság-ellenőrző szolgáltatásban. [Source: incidents/bridge.md#0]
> - **2026. október 16. – Project Beacon Lab:** egy gyakorlófeladat után bekapcsolva maradt egy duplikált riasztási feliratkozás. [Source: incidents/beacon-lab.md#0]
> - **2026. október 27. – Project Atlas Archive:** a köteg jegyzékében használt, a rendszerrel inkompatibilis dátumformátum. [Source: incidents/atlas-archive.md#0]

Retrieved sources — incidents/atlas-archive.md#0, incidents/atlas.md#0, incidents/beacon-lab.md#0, incidents/beacon.md#0, incidents/bridge-north.md#0, incidents/bridge.md#0.

**Local Graph RAG**

> A 2026 augusztusa és októbere közötti lezárt incidensek okai:
>
> - **2026. augusztus 25. — Project Beacon:** egy csereként beszerelt hálózati kapcsoló hibás firmware-e okozott időszakos hálózati kimaradásokat. [Source: incidents/beacon.md#0]
> - **2026. szeptember 30. — Project Bridge North:** kimerült a helyi nyomtatási sor kvótája, ezért nem tudták kinyomtatni az oktatási átadási csomagokat. [Source: incidents/bridge-north.md#0]
> - **2026. október 27. — Project Atlas Archive:** az átadott csomag jegyzékében nem kompatibilis dátumformátum szerepelt, ezért a rendszer elutasította a tételt. [Source: incidents/atlas-archive.md#0]

Retrieved sources — incidents/beacon.md#0, incidents/atlas-archive.md#0, incidents/bridge-north.md#0, vendors/greenwire.md#0, projects/beacon.md#0, people/roles.md#2, projects/bridge-north.md#0, vendors/clearid-audit.md#0, company.md#0, policies/vendors.md#0, vendors/novacloud.md#0, emails/north-rota.md#0.

### Q12 — Milyen rendszeres felülvizsgálati és megőrzési határidőket kell betartani a külsős hozzáféréseknél, a beszállítóknál és a projektiratoknál?

**Vector Standard**

> A rendelkezésre álló források nem határoznak meg rendszeres felülvizsgálati vagy megőrzési határidőt a külsős hozzáférésekre és a beszállítókra. A projektiratoknál csak a bizalmas projektfájlok megőrzési ideje szerepel: a projekt lezárásától számított 24 hónap. A megőrzési időt elindító eseményt a tulajdonos rögzíti; a dokumentum piszkozatának létrehozási dátuma nem indítja el az órát. [Source: policies/data.md#0]
>
> A források nem írnak elő rendszeres felülvizsgálati gyakoriságot ezekre a hozzáférésekre, beszállítókra vagy iratokra.

Retrieved sources — people/roles.md#0, policies/data.md#0, projects/beacon.md#0, projects/atlas.md#6.

**Vector Multi-step**

> Nincs elegendő információ a korpuszban.

Retrieved sources — people/roles.md#0, vendors/clearid-audit.md#0, policies/data.md#0, people/roles.md#3.

**Reviewed Graph RAG**

> - **Külsős hozzáférések:** az ideiglenes fiók kezdeti érvényessége legfeljebb **30 nap**; a megújítási kérelmet **5 nappal a lejárat előtt** kell benyújtani. [Source: policies/access.md#0]
> - **Beszállítók:** a kockázatukat **évente egyszer**, a szolgáltatási teljesítményüket **negyedévente** kell felülvizsgálni. [Source: policies/vendors.md#0]
> - **Projektiratok:** a bizalmas projektfájlokat a projekt lezárásától számítva **24 hónapig** kell megőrizni. A megőrzési idő kezdetét rögzíteni kell; a piszkozat létrehozási dátuma nem indítja el az időszakot. [Source: policies/data.md#0]

Retrieved sources — policies/access.md#0, policies/data.md#0, policies/vendors.md#0.

**Local Graph RAG**

> A forrásrészletek alapján:
>
> - **Külsős hozzáférések:** A rendszeres felülvizsgálatukra nincs megadott határidő. A ClearID Audit Kft. terminál-hozzáférési auditot végez a Project Bridge North számára, de a leírás nem közöl auditgyakoriságot. [Source: vendors/clearid-audit.md#0]
> - **Beszállítók:** A beszállítói kockázatot évente, a szolgáltatási teljesítményt negyedévente kell felülvizsgálni. Minden megállapodásnál rögzíteni kell a belső szerződésfelelőst, valamint a megújítás vagy a fix lejárat dátumát; ezeket külön kell kezelni. [Source: policies/vendors.md#0]
> - **Projektiratok:** A bizalmas projektfájlokat a projekt lezárásától számítva 24 hónapig kell megőrizni. A nyilvános képzési anyagokat visszavonásuktól számítva 12 hónapig. A megőrzési időt elindító eseményt a tulajdonos rögzíti; a piszkozat létrehozási dátuma egyik határidőt sem indítja el. [Source: policies/data.md#0]

Retrieved sources — policies/data.md#0, vendors/clearid-audit.md#0, incidents/beacon.md#0, meetings/beacon-acceptance.md#3, vendors/greenwire.md#0, projects/beacon.md#0, company.md#0, emails/finance-training.md#0, emails/invoice-allocation.md#0, projects/bridge-north.md#0, incidents/bridge-north.md#0, people/roles.md#2, projects/beacon-lab.md#0, emails/north-rota.md#0, policies/vendors.md#0, vendors/novacloud.md#0.

</details>

The [DEQC research](deqc.md) is a separate experiment.
