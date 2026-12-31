CREATE TABLE meta(key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE configs(rev INTEGER PRIMARY KEY, raw TEXT NOT NULL, hash TEXT NOT NULL,
 normalized TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE agents(id TEXT PRIMARY KEY, role TEXT NOT NULL, goal_ref TEXT NOT NULL,
 active INTEGER NOT NULL DEFAULT 1 CHECK(active IN(0,1)));
CREATE TABLE work(agent TEXT PRIMARY KEY REFERENCES agents(id), rev INTEGER NOT NULL,
 data TEXT NOT NULL, updated REAL NOT NULL);
CREATE TABLE focus(agent TEXT PRIMARY KEY REFERENCES agents(id), rev INTEGER NOT NULL,
 mode TEXT NOT NULL, task TEXT NOT NULL, phase TEXT NOT NULL, scopes TEXT NOT NULL,
 dependencies TEXT NOT NULL, allowed_requests TEXT NOT NULL, reason TEXT NOT NULL,
 progress TEXT NOT NULL, source TEXT NOT NULL, updated REAL NOT NULL, review_at REAL NOT NULL);
CREATE TABLE sessions(id TEXT PRIMARY KEY, agent TEXT REFERENCES agents(id), active INTEGER NOT NULL DEFAULT 0,
 epoch INTEGER NOT NULL DEFAULT 1, used_chars INTEGER NOT NULL DEFAULT 0,
 critical_chars INTEGER NOT NULL DEFAULT 0, checkpoint INTEGER NOT NULL DEFAULT 0,
 last_check REAL NOT NULL DEFAULT 0, last_recovery REAL NOT NULL DEFAULT 0,
 seen_work TEXT NOT NULL DEFAULT '{}', seen_focus INTEGER NOT NULL DEFAULT 0,
 probe_token TEXT, probe_confirmed TEXT NOT NULL DEFAULT '{}', created REAL NOT NULL);
CREATE UNIQUE INDEX live_agent ON sessions(agent) WHERE active=1 AND agent IS NOT NULL;
CREATE TABLE hook_observations(session TEXT NOT NULL REFERENCES sessions(id), event TEXT NOT NULL,
 origin TEXT NOT NULL, count INTEGER NOT NULL, last_at REAL NOT NULL, tool TEXT,
 PRIMARY KEY(session,event,origin));
CREATE TABLE hook_receipts(key TEXT PRIMARY KEY, created REAL NOT NULL);
CREATE TABLE objects(id TEXT PRIMARY KEY, owner TEXT NOT NULL REFERENCES agents(id), kind TEXT NOT NULL,
 manifest TEXT NOT NULL, description TEXT NOT NULL, created REAL NOT NULL);
CREATE TABLE labels(name TEXT PRIMARY KEY, object_id TEXT NOT NULL REFERENCES objects(id),
 owner TEXT NOT NULL REFERENCES agents(id), rev INTEGER NOT NULL, updated REAL NOT NULL);
CREATE TABLE threads(id TEXT PRIMARY KEY, creator TEXT NOT NULL, subject TEXT NOT NULL,
 scopes TEXT NOT NULL, summary TEXT NOT NULL DEFAULT '', summary_through INTEGER NOT NULL DEFAULT 0,
 rev INTEGER NOT NULL DEFAULT 1, updated REAL NOT NULL);
CREATE TABLE thread_members(thread TEXT REFERENCES threads(id), agent TEXT REFERENCES agents(id),
 updated REAL NOT NULL, PRIMARY KEY(thread,agent));
CREATE TABLE messages(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT NOT NULL UNIQUE,
 sender TEXT NOT NULL, sender_kind TEXT NOT NULL, kind TEXT NOT NULL,
 title TEXT NOT NULL, summary TEXT NOT NULL, body TEXT NOT NULL, scopes TEXT NOT NULL,
 tags TEXT NOT NULL, metadata TEXT NOT NULL, evidence TEXT NOT NULL, claim TEXT NOT NULL,
 thread TEXT REFERENCES threads(id), parent TEXT REFERENCES messages(id),
 replaces TEXT REFERENCES messages(id), lifecycle TEXT NOT NULL DEFAULT 'stored',
 created REAL NOT NULL, archived_at REAL);
CREATE INDEX active_messages ON messages(lifecycle,seq);
CREATE TABLE deliveries(message TEXT REFERENCES messages(id), agent TEXT REFERENCES agents(id),
 route TEXT NOT NULL, score INTEGER NOT NULL, work_rev INTEGER NOT NULL, config_rev INTEGER NOT NULL,
 created REAL NOT NULL, read_at REAL, handled_at REAL, disposition TEXT, note TEXT,
 last_epoch INTEGER NOT NULL DEFAULT 0, last_checkpoint INTEGER NOT NULL DEFAULT -10000,
 emissions INTEGER NOT NULL DEFAULT 0, eligible_checks INTEGER NOT NULL DEFAULT 0,
 PRIMARY KEY(message,agent));
CREATE INDEX pending_delivery ON deliveries(agent,handled_at);
CREATE TABLE feedback(agent TEXT REFERENCES agents(id),sender TEXT,tag TEXT,until_at REAL NOT NULL,
 PRIMARY KEY(agent,sender,tag));
CREATE TABLE dependencies(child TEXT REFERENCES messages(id),parent TEXT REFERENCES messages(id),
 PRIMARY KEY(child,parent));
CREATE TABLE usages(agent TEXT REFERENCES agents(id), message TEXT REFERENCES messages(id),scope TEXT NOT NULL,
 PRIMARY KEY(agent,message,scope));
CREATE TABLE alerts(target TEXT REFERENCES messages(id), source TEXT REFERENCES messages(id),
 reason TEXT NOT NULL, created REAL NOT NULL, PRIMARY KEY(target,source));
CREATE TABLE requests(id TEXT PRIMARY KEY REFERENCES messages(id),target TEXT REFERENCES agents(id),
 requester TEXT REFERENCES agents(id),type TEXT NOT NULL,object_id TEXT,
 request_key TEXT NOT NULL, criteria TEXT NOT NULL, blocker TEXT NOT NULL,
 state TEXT NOT NULL DEFAULT 'proposed',rev INTEGER NOT NULL DEFAULT 1,
 defer_until REAL, response_message TEXT REFERENCES messages(id), updated REAL NOT NULL);
CREATE UNIQUE INDEX live_request_key ON requests(target,request_key)
 WHERE state NOT IN('resolved','declined','cancelled');
CREATE TABLE request_waiters(request TEXT REFERENCES requests(id), agent TEXT REFERENCES agents(id),
 blocker TEXT NOT NULL, resolved_at REAL, resolution TEXT, PRIMARY KEY(request,agent));
CREATE TABLE request_links(request TEXT REFERENCES requests(id), depends_on TEXT REFERENCES requests(id),
 PRIMARY KEY(request,depends_on));
CREATE TABLE commitments(agent TEXT REFERENCES agents(id), request TEXT REFERENCES requests(id),
 state TEXT NOT NULL, updated REAL NOT NULL, PRIMARY KEY(agent,request));
CREATE TABLE batches(id TEXT PRIMARY KEY,session TEXT REFERENCES sessions(id),agent TEXT REFERENCES agents(id),
 epoch INTEGER NOT NULL, focus_rev INTEGER NOT NULL, config_rev INTEGER NOT NULL,
 status TEXT NOT NULL, text TEXT NOT NULL, char_count INTEGER NOT NULL, critical INTEGER NOT NULL,
 restore INTEGER NOT NULL, created REAL NOT NULL, lease_until REAL NOT NULL, emitted REAL, snapshot TEXT NOT NULL DEFAULT '{}');
CREATE TABLE batch_items(batch TEXT REFERENCES batches(id),message TEXT REFERENCES messages(id),
 PRIMARY KEY(batch,message));
CREATE TABLE hot(message TEXT PRIMARY KEY REFERENCES messages(id), selected_by TEXT NOT NULL,
 note TEXT NOT NULL, reviewed_at REAL NOT NULL);
CREATE TABLE idempotency(actor TEXT NOT NULL,key TEXT NOT NULL,operation TEXT NOT NULL,
 fingerprint TEXT NOT NULL,result TEXT NOT NULL,created REAL NOT NULL,PRIMARY KEY(actor,key));
CREATE TABLE events(seq INTEGER PRIMARY KEY AUTOINCREMENT,id TEXT NOT NULL UNIQUE,
 kind TEXT NOT NULL,actor TEXT NOT NULL,entity TEXT NOT NULL,data TEXT NOT NULL,created REAL NOT NULL);
CREATE TABLE maintenance(key TEXT PRIMARY KEY,value TEXT NOT NULL);
