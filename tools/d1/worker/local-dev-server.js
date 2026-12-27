'use strict';

// Runs the ledger Worker on this computer, with a SQLite file in place of D1:
// npm run ledger:dev:node. See ../README.md.
const fs = require('fs');
const http = require('http');
const path = require('path');
const { DatabaseSync } = require('node:sqlite');
const { handleRequest } = require('./index');

const DEFAULT_HOST = '127.0.0.1';
const DEFAULT_PORT = 8787;
const DEFAULT_DB = path.join(__dirname, '.wrangler/state/local-ledger.sqlite');
const MIGRATIONS = path.join(__dirname, '../migrations');

function main() {
  const { server, sqlite, dbPath, host } = start(process.env);

  server.on('error', error => {
    sqlite.close();
    fail(listenProblem(error, host, process.env.PORT || DEFAULT_PORT));
  });
  server.on('listening', () => {
    console.log(`OAT ledger Worker dev server listening at http://${host.includes(':') ? `[${host}]` : host}:${server.address().port}`);
    console.log(`SQLite ledger: ${dbPath}`);
    if (!isThisComputer(host)) console.log('Other computers can reach it. Each request needs the LEDGER_API_TOKEN.');
  });

  let stopping = false;
  const stop = () => {
    if (stopping) process.exit(1); // asked twice: don't wait for open requests
    stopping = true;
    server.close(() => {
      sqlite.close();
      console.log('Stopped.');
      process.exit(0);
    });
    server.closeIdleConnections();
    setTimeout(() => server.closeAllConnections(), 1000).unref();
  };
  process.on('SIGINT', stop);
  process.on('SIGTERM', stop);
}

function fail(message) {
  console.error(message);
  process.exit(1);
}

// Checks the settings, opens the ledger and starts listening. Throws an Error with one clear line if it can't.
function start(settings) {
  const host = settings.HOST || DEFAULT_HOST;
  const token = settings.LEDGER_API_TOKEN || '';
  const port = Number(settings.PORT || DEFAULT_PORT);
  if (!Number.isInteger(port) || port < 0 || port > 65535) throw new Error(`PORT must be a number from 0 to 65535, not "${settings.PORT}".`);
  if (!token && !isThisComputer(host)) {
    throw new Error(`HOST=${host} would let other computers use the ledger without a token. Set LEDGER_API_TOKEN too, or leave HOST out.`);
  }

  const dbPath = settings.LEDGER_SQLITE_PATH || DEFAULT_DB;
  // Only the usual folder is made. A folder you named and that isn't there is more likely a typing mistake.
  if (settings.LEDGER_SQLITE_PATH && !fs.existsSync(path.dirname(path.resolve(dbPath)))) {
    throw new Error(`LEDGER_SQLITE_PATH is in a folder that doesn't exist: ${path.dirname(path.resolve(dbPath))}`);
  }
  let db;
  try {
    db = createD1Database(dbPath);
  } catch (error) {
    throw new Error(`Can't open the ledger ${dbPath}: ${error.message}`);
  }

  const env = {
    DB: db,
    LEDGER_API_TOKEN: token,
    // Without a token it answers only this computer: see refusal().
    LEDGER_ALLOW_UNAUTHENTICATED: token ? 'false' : 'true',
    UNSPLASH_ACCESS_KEY: settings.UNSPLASH_ACCESS_KEY || '',
    PEXELS_ACCESS_KEY: settings.PEXELS_ACCESS_KEY || '',
    GOOGLE_SERVICE_ACCOUNT_EMAIL: settings.GOOGLE_SERVICE_ACCOUNT_EMAIL || '',
    GOOGLE_SERVICE_ACCOUNT_PRIVATE_KEY: settings.GOOGLE_SERVICE_ACCOUNT_PRIVATE_KEY || '',
    SHEET_ID: settings.SHEET_ID || ''
  };
  const server = http.createServer((req, res) => {
    handleNodeRequest(req, res, env).catch(error => {
      if (res.headersSent) return res.destroy();
      res.writeHead(error.status || 500, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: error.message }));
    });
  });
  server.listen(port, host);
  return { server, sqlite: db.sqlite, dbPath, host };
}

function listenProblem(error, host, port) {
  if (error.code === 'EADDRINUSE') return `Port ${port} is already in use. Stop the other server, or choose another port, such as PORT=${Number(port) + 1}.`;
  if (error.code === 'EACCES') return `This account may not use port ${port}. Choose one above 1023.`;
  return `Can't listen on ${host}, port ${port}: ${error.message}`;
}

// --- Who may ask ---

function isThisComputer(host) {
  const name = String(host).toLowerCase().replace(/^\[|\]$/g, '');
  return name === 'localhost' || name === '::1' || /^127\.\d{1,3}\.\d{1,3}\.\d{1,3}$/.test(name);
}

function hostOf(address) {
  try {
    return new URL(address).hostname;
  } catch {
    return '';
  }
}

// Without a token, "only this computer" isn't enough: any website open in a
// browser here could send requests too, and the Worker lets every site read the
// answers. So a page from elsewhere is refused. Its address is in Origin, or it
// shows in Sec-Fetch-Site; and in Host, when the site points its own name at
// 127.0.0.1. With a token, a page without it gets nowhere.
function refusal(headers) {
  if (!isThisComputer(hostOf(`http://${headers.host}`))) return `the address ${headers.host || '(none)'}`;
  if (headers.origin !== undefined && !isThisComputer(hostOf(headers.origin))) return `a page of ${headers.origin}`;
  if (headers['sec-fetch-site'] === 'cross-site') return 'a page of another website';
  return '';
}

async function handleNodeRequest(req, res, env) {
  if (env.LEDGER_ALLOW_UNAUTHENTICATED === 'true') {
    const from = refusal(req.headers);
    if (from) {
      const why = `Refused a request from ${from}. To allow it, start the server with a LEDGER_API_TOKEN and send that token.`;
      console.error(why.replace(/[^\x20-\x7e]/g, '?'));
      req.resume();
      res.writeHead(403, { 'Content-Type': 'application/json' });
      res.end(JSON.stringify({ error: why }));
      return;
    }
  }
  const request = await toFetchRequest(req);
  const response = await handleRequest(request, env);
  const body = Buffer.from(await response.arrayBuffer());
  res.writeHead(response.status, Object.fromEntries(response.headers.entries()));
  res.end(body);
}

function toFetchRequest(req) {
  return new Promise((resolve, reject) => {
    const chunks = [];
    req.on('data', chunk => chunks.push(chunk));
    req.on('error', reject);
    req.on('end', () => {
      const body = chunks.length === 0 ? undefined : Buffer.concat(chunks);
      try {
        resolve(new Request(`http://${req.headers.host}${req.url}`, {
          method: req.method,
          headers: req.headers,
          body: req.method === 'GET' || req.method === 'HEAD' ? undefined : body
        }));
      } catch (error) {
        reject(Object.assign(new Error(`Not a request the ledger understands: ${error.message}`), { status: 400 }));
      }
    });
  });
}

// --- SQLite in place of D1 ---

function createD1Database(dbPath) {
  fs.mkdirSync(path.dirname(dbPath), { recursive: true });
  const sqlite = new DatabaseSync(dbPath);
  try {
    sqlite.exec('PRAGMA foreign_keys = ON');
    migrate(sqlite);
  } catch (error) {
    sqlite.close();
    throw error;
  }
  return new SqliteD1Database(sqlite);
}

// Runs the migrations this ledger hasn't had, each one whole or not at all.
// They're noted in the table wrangler uses. A ledger from before that note has
// had only the first, which can be run again.
function migrate(sqlite) {
  sqlite.exec(`CREATE TABLE IF NOT EXISTS d1_migrations (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT UNIQUE,
    applied_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP NOT NULL
  )`);
  const done = new Set(sqlite.prepare('SELECT name FROM d1_migrations').all().map(row => row.name));
  for (const name of fs.readdirSync(MIGRATIONS).filter(file => file.endsWith('.sql')).sort()) {
    if (done.has(name)) continue;
    whole(sqlite, () => {
      sqlite.exec(fs.readFileSync(path.join(MIGRATIONS, name), 'utf8'));
      sqlite.prepare('INSERT INTO d1_migrations (name) VALUES (?)').run(name);
    });
  }
}

function whole(sqlite, work) {
  sqlite.exec('BEGIN');
  try {
    const result = work();
    sqlite.exec('COMMIT');
    return result;
  } catch (error) {
    if (sqlite.isTransaction) sqlite.exec('ROLLBACK');
    throw error;
  }
}

// The part of D1 that the Worker uses, with D1's answers and refusals.
// local-dev-server.test.js asks both the same questions.
class SqliteD1Database {
  constructor(sqlite) {
    this.sqlite = sqlite;
  }

  prepare(sql) {
    return new SqliteD1Statement(this.sqlite, sql);
  }

  // All of them or, if one fails, none.
  async batch(statements) {
    if (statements.length === 0) throw new Error('D1_ERROR: No SQL statements detected.');
    return whole(this.sqlite, () => statements.map(statement => statement.execute()));
  }
}

class SqliteD1Statement {
  constructor(sqlite, sql, values = []) {
    this.sqlite = sqlite;
    this.sql = sql;
    this.values = values;
  }

  bind(...values) {
    return new SqliteD1Statement(this.sqlite, this.sql, values.map(toSqlite));
  }

  async run() {
    return this.execute();
  }

  async all() {
    return this.execute();
  }

  async first(column) {
    const [row] = this.execute().results;
    if (!row) return null;
    if (column === undefined) return row;
    if (!(column in row)) throw new Error(`D1_COLUMN_NOTFOUND: Column not found (${column})`);
    return row[column];
  }

  execute() {
    const started = Date.now();
    try {
      this.checkCount();
      const before = this.count('total_changes()');
      const results = this.sqlite.prepare(this.sql).all(...this.values).map(fromSqlite);
      const changes = this.count('total_changes()') - before;
      return {
        success: true,
        meta: { duration: Date.now() - started, changes, last_row_id: this.count('last_insert_rowid()'), changed_db: changes > 0 },
        results
      };
    } catch (error) {
      throw asD1Error(error);
    }
  }

  count(what) {
    return this.sqlite.prepare(`SELECT ${what} AS n`).get().n;
  }

  // SQLite takes a missing value for NULL; D1 refuses. EXPLAIN takes the same
  // values and runs nothing, so one value too many must fail and none too many mustn't.
  checkCount() {
    const fits = values => {
      try {
        this.sqlite.prepare(`EXPLAIN ${this.sql}`).all(...values);
        return true;
      } catch (error) {
        if (error.errcode === 25) return false; // SQLITE_RANGE
        throw error;
      }
    };
    if (!fits(this.values) || fits([...this.values, null])) throw new Error('D1_ERROR: Wrong number of parameter bindings for SQL query.');
  }
}

function toSqlite(value) {
  if (value === null || typeof value === 'number' || typeof value === 'string') return value;
  if (typeof value === 'boolean') return value ? 1 : 0;
  if (value instanceof ArrayBuffer) return new Uint8Array(value);
  if (ArrayBuffer.isView(value)) return value;
  if (Array.isArray(value)) return Uint8Array.from(value);
  throw new Error(`D1_TYPE_ERROR: Type '${typeof value}' not supported for value '${String(value)}'`);
}

function fromSqlite(row) {
  return Object.fromEntries(Object.entries(row).map(([name, value]) => [name, value instanceof Uint8Array ? Array.from(value) : value]));
}

const CONSTRAINTS = { 275: 'CHECK', 787: 'FOREIGNKEY', 1299: 'NOTNULL', 1555: 'PRIMARYKEY', 2067: 'UNIQUE' };

function asD1Error(error) {
  if (error.errcode === undefined) return error;
  const kind = CONSTRAINTS[error.errcode];
  const code = kind ? `SQLITE_CONSTRAINT (extended: SQLITE_CONSTRAINT_${kind})` : error.errcode === 1 ? 'SQLITE_ERROR' : `SQLite error ${error.errcode}`;
  return new Error(`D1_ERROR: ${error.message}: ${code}`, { cause: error });
}

if (require.main === module) {
  try {
    main();
  } catch (error) {
    fail(error.message);
  }
}

module.exports = {
  createD1Database,
  SqliteD1Database,
  SqliteD1Statement,
  handleNodeRequest
};
