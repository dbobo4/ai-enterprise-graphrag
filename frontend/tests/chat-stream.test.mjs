import assert from "node:assert/strict";
import test from "node:test";
import { readChatStream, requestChat } from "../app/chat-stream.ts";

const source = { source: "projects/bridge.md", chunk: 0, reference: "projects/bridge.md#0", snippet: "Tamás Fekete" };
const sources = { type: "sources", sources: [source], top_k: 4 };
const done = { type: "done" };

test("search selection sends the correct backend mode and keeps streaming sources", async t => {
  const calls = [];
  t.mock.method(globalThis, "fetch", async (path, options) => {
    calls.push({ path, options });
    return response([frames([sources, { type: "token", text: "Answer" }, done])]);
  });
  for (const mode of ["standard", "multi-step", "local-graph", "global-graph", "drift", "ppr", "auto"]) {
    const signal = new AbortController().signal;
    const received = [];
    await readChatStream(await requestChat("Who leads Bridge?", mode, signal), event => received.push(event), signal);
    const { path, options } = calls.at(-1);
    assert.equal(path, "/api/chat/stream");
    assert.equal(options.signal, signal);
    assert.deepEqual(JSON.parse(options.body), { question: "Who leads Bridge?", top_k: 4, mode });
    assert.deepEqual(received[0], sources);
    assert.deepEqual(received.at(-1), done);
  }
  for (const mode of ["standard", "multi-step"]) {
    await requestChat("What was approved?", mode, new AbortController().signal, "  minutes.md  ");
    assert.deepEqual(JSON.parse(calls.at(-1).options.body), { question: "What was approved?", top_k: 4, mode, filename: "minutes.md" });
  }
  await requestChat("What was approved?", "standard", new AbortController().signal, " ");
  assert.deepEqual(JSON.parse(calls.at(-1).options.body), { question: "What was approved?", top_k: 4, mode: "standard" });
  for (const mode of ["local-graph", "global-graph", "drift", "ppr", "auto"]) {
    await requestChat("What was approved?", mode, new AbortController().signal, "minutes.md");
    assert.deepEqual(JSON.parse(calls.at(-1).options.body), { question: "What was approved?", top_k: 4, mode });
  }
});

test("stream carries valid DRIFT and PPR diagnostics and rejects incomplete payloads", async () => {
  const drift = { ...sources, routed_mode: "drift", drift_retrieval: {
    reports_selected: 3, selection_calls: 1, primer_calls: 1, refinement_calls: 2, final_calls: 1,
    steps: [{ question: "Who leads Bridge?", quote: "Tamás Fekete", reference: source.reference, vector_fallback: false }],
    stop_reason: "no new questions", context_tokens: 110,
  } };
  const ppr = { ...sources, ppr_retrieval: { damping: 0.85, ranked_entities: 12, projection_seconds: 0.2, pagerank_seconds: 0.02 } };
  const signal = new AbortController().signal;
  for (const event of [drift, ppr]) {
    const received = [];
    await readChatStream(response([frames([event, done])]), event => received.push(event), signal);
    assert.deepEqual(received, [event, done]);
  }
  await assert.rejects(readChatStream(response([frames([{ ...drift, drift_retrieval: {} }, done])]), () => {}, signal), /Invalid DRIFT/);
  await assert.rejects(readChatStream(response([frames([{ ...ppr, ppr_retrieval: {} }, done])]), () => {}, signal), /Invalid PPR/);
});

test("Auto sources preserve the selected mode and Global metrics", async () => {
  const routed = { ...sources, routed_mode: "global-graph",
    routing: { seconds: 0.3, calls: 1, usage: { input_tokens: 20, output_tokens: 5, total_tokens: 25 } },
    global_retrieval: { reports_available: 9, reports_selected: 4, positive_answers: 2, used_answers: 1, context_tokens: 100 } };
  const events = [routed, { type: "token", text: "Summarized evidence" }, done];
  const received = [];
  const signal = new AbortController().signal;
  await readChatStream(response([frames(events)]), event => received.push(event), signal);
  assert.deepEqual(received, events);
  const unavailable = { type: "error", message: "Global Graph RAG requires a current community index." };
  await assert.rejects(readChatStream(response([frames([routed, unavailable])]), event => received.push(event), signal), /community index/);
  assert.equal(received.at(-2).routed_mode, "global-graph");
});

test("stream preserves only the supplied subgraph and rejects a link with a missing endpoint", async () => {
  const subgraph = { nodes: [{ id: "person", label: "Person", name: "Tamás Fekete" }, { id: "bridge", label: "Project", name: "Bridge" }],
    edges: [{ start: "person", kind: "LEADS", end: "bridge" }] };
  const retrieval = { anchors: 2, candidate_nodes: 7, candidate_edges: 5, ranked_nodes: 5, ranked_edges: 4,
    used_nodes: 2, used_edges: 1, context_tokens: 80, top_k_limited: true, token_budget_limited: true };
  const events = [{ ...sources, subgraph, retrieval }, done];
  const received = [];
  const signal = new AbortController().signal;
  await readChatStream(response([frames(events)]), event => received.push(event), signal);
  assert.deepEqual(received, events);
  const invalid = { ...sources, subgraph: { ...subgraph, nodes: subgraph.nodes.slice(0, 1) } };
  await assert.rejects(readChatStream(response([frames([invalid, done])]), () => {}, signal), /Invalid chat subgraph edge/);
});

test("Local fallback preserves the Auto route and rejects a discarded subgraph", async () => {
  const event = { ...sources, routed_mode: "local-graph", fallback: "standard" };
  const received = [];
  const signal = new AbortController().signal;
  await readChatStream(response([frames([event, done])]), item => received.push(item), signal);
  assert.deepEqual(received, [event, done]);
  const invalid = { ...event, subgraph: { nodes: [], edges: [] } };
  await assert.rejects(readChatStream(response([frames([invalid, done])]), () => {}, signal), /Invalid chat fallback/);
});

function frames(events, newline = "\n") {
  let text = "";
  for (const event of events) text += `data: ${JSON.stringify(event)}${newline}${newline}`;
  return new TextEncoder().encode(text);
}

function response(chunks, cancel = () => {}, keepOpen = false) {
  let index = 0;
  return new Response(new ReadableStream({
    pull(controller) {
      if (index < chunks.length) controller.enqueue(chunks[index++]);
      else if (!keepOpen) controller.close();
    },
    cancel,
  }), { headers: { "Content-Type": "text/event-stream" } });
}

test("split UTF-8 characters and SSE frames preserve source order and assemble partial answers", async () => {
  const events = [sources, { type: "token", text: "Tamás " }, { type: "token", text: "Fekete\n[Source: projects/bridge.md#0]" }, done];
  const chunks = [];
  for (const byte of frames(events)) chunks.push(Uint8Array.of(byte));
  const received = [];
  let answer = "";
  await readChatStream(response(chunks), event => {
    received.push(event);
    if (event.type === "token") answer += event.text;
  }, new AbortController().signal);
  assert.deepEqual(received, events);
  assert.equal(answer, "Tamás Fekete\n[Source: projects/bridge.md#0]");
});

test("CRLF boundaries and multiple events in one chunk are read correctly", async () => {
  const events = [sources, done];
  const encoded = frames(events, "\r\n");
  for (const chunks of [[encoded], Array.from(encoded, byte => Uint8Array.of(byte))]) {
    const received = [];
    await readChatStream(response(chunks), event => received.push(event), new AbortController().signal);
    assert.deepEqual(received, events);
  }
});

test("server errors preserve the partial answer and do not become successful completion", async () => {
  const events = [sources, { type: "token", text: "Partial answer" }, { type: "error", message: "The answer could not be completed." }];
  let answer = "";
  await assert.rejects(readChatStream(response([frames(events)]), event => {
    if (event.type === "token") answer += event.text;
  }, new AbortController().signal), /could not be completed/);
  assert.equal(answer, "Partial answer");
});

test("unexpected end without a done event is an error", async () => {
  await assert.rejects(readChatStream(response([frames([sources])]), () => {}, new AbortController().signal), /interrupted/);
});

test("abort interrupts a pending read and cancels the HTTP reader", async () => {
  const controller = new AbortController();
  let cancelled = 0;
  let seen;
  const tokenSeen = new Promise(resolve => { seen = resolve; });
  const pending = readChatStream(response([frames([sources, { type: "token", text: "Partial" }])], () => { cancelled++; }, true), event => {
    if (event.type === "token") seen();
  }, controller.signal);
  await tokenSeen;
  controller.abort();
  await assert.rejects(pending, { name: "AbortError" });
  assert.equal(cancelled, 1);
});

test("abort prevents additional buffered tokens from being displayed", async () => {
  const controller = new AbortController();
  const events = [sources, { type: "token", text: "First" }, { type: "token", text: "Second" }, done];
  let answer = "";
  await assert.rejects(readChatStream(response([frames(events)]), event => {
    if (event.type === "token") { answer += event.text; controller.abort(); }
  }, controller.signal), { name: "AbortError" });
  assert.equal(answer, "First");
});

test("HTTP failures and malformed stream frames are rejected", async () => {
  await assert.rejects(readChatStream(new Response("Unavailable", { status: 503 }), () => {}, new AbortController().signal));
  await assert.rejects(readChatStream(response([new TextEncoder().encode("data: broken\n\n")]), () => {}, new AbortController().signal));
  const invalidEvents = [
    { type: "token" }, { type: "unknown" }, { ...sources, top_k: "4" }, { ...sources, sources: [null] },
    { ...sources, sources: [{ ...source, chunk: 0.5 }] }, { ...sources, retrieval: {} },
    { ...sources, routed_mode: "auto" }, { ...sources, routing: { calls: 1, seconds: -1 } },
    { ...sources, global_retrieval: { reports_selected: 2 } },
  ];
  for (const invalid of invalidEvents) {
    await assert.rejects(readChatStream(response([frames([invalid, done])]), () => {}, new AbortController().signal), /Invalid chat/);
  }
});
