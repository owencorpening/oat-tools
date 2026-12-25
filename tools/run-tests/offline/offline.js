'use strict';

// Loaded into every Node test: only this computer can be reached. Anything
// else fails and is written down, so a test that hides the error still fails.
const fs = require('fs');
const net = require('net');

const HERE = /^(localhost|127(\.\d+){3}|::1|::|0\.0\.0\.0|)$/i;
const connect = net.Socket.prototype.connect;

net.Socket.prototype.connect = function (...args) {
  const first = Array.isArray(args[0]) ? args[0][0] : args[0]; // net.connect passes [options, callback]
  const options = first && typeof first === 'object' ? first : { port: first, host: typeof args[1] === 'string' ? args[1] : '' };
  const isPath = options.path || (typeof first === 'string' && !/^\d+$/.test(first));
  const host = String(options.host || '');
  if (isPath || HERE.test(host)) return connect.apply(this, args);
  if (process.env.OFFLINE_LOG) fs.appendFileSync(process.env.OFFLINE_LOG, `${host}\n`);
  process.nextTick(() => this.destroy(new Error(`Tests must not use the network (${host})`)));
  return this;
};
