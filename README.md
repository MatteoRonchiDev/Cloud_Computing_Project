# Presenze Knative

Un piccolo sito per registrare le presenze a lezione, costruito per mostrare l'**autoscaling basato sulle richieste con scale-to-zero di Knative Serving**.

Il sito resta a **zero pod** durante la lezione, quando nessuno lo usa. Quando il docente chiede di firmare, Knative lo porta in pochi secondi a **N pod**, poi lo riporta a zero. Gli studenti inseriscono matricola e codice lezione; il docente apre la sessione di firma e consulta l'elenco dei presenti.

> Final Project 2 · Cloud Computing · Università degli Studi di Milano-Bicocca · a.a. 2026/27
> Autori: Francesca Tentori, Matteo Ronchi

---

## Indice

1. [Architettura](#architettura)
2. [Struttura del repository](#struttura-del-repository)
3. [Problemi frequenti](#problemi-frequenti)
4. [Licenza](#licenza)

---

## Architettura

Solo il sito scala a zero. Redis, che conserva le presenze, resta sempre acceso.

```mermaid
flowchart LR
    S[Studenti] --> K[Kourier<br/>ingresso HTTP]
    D[Docente] --> K
    K -->|sito a 0 pod| A[Activator]
    A --> P[Sito presenze<br/>Knative Service<br/>da 0 a N pod]
    K -->|pod già pronti| P
    A -.->|avvisa| AS[Autoscaler KPA]
    AS -.->|decide quanti pod| P
    P -->|salva le firme| R[(Redis<br/>StatefulSet + PVC)]
```

- **Sito presenze**: applicazione FastAPI senza stato, distribuita come Knative Service.
- **Redis**: database delle presenze, gestito come StatefulSet con volume persistente. Le matricole sono salvate in un insieme (SET), quindi una firma ripetuta non viene contata due volte.
- **Kourier, Activator, Autoscaler**: componenti installati da Knative. Quando il sito è a zero pod, l'activator trattiene la richiesta e avvisa l'autoscaler, che fa partire un pod.

---

## Struttura del repository



---

## Problemi frequenti

| Problema | Causa probabile | Soluzione |
| --- | --- | --- |


---

## Licenza

Distribuito con licenza MIT. Vedete il file [LICENSE](LICENSE).
