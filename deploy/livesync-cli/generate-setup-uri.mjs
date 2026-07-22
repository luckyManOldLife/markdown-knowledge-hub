import { encrypt } from "octagonal-wheels/encryption/encryption";

function required(name) {
  const value = process.env[name]?.trim();
  if (!value) {
    throw new Error(`${name} is required`);
  }
  return value;
}

const setupPassphrase = required("LIVESYNC_SETUP_URI_PASSPHRASE");
const settings = {
  couchDB_URI: required("LIVESYNC_COUCHDB_URL"),
  couchDB_USER: required("COUCHDB_USER"),
  couchDB_PASSWORD: required("COUCHDB_PASSWORD"),
  couchDB_DBNAME: required("COUCHDB_DATABASE"),
  syncOnStart: true,
  gcDelay: 0,
  periodicReplication: true,
  syncOnFileOpen: true,
  encrypt: true,
  passphrase: required("LIVESYNC_E2EE_PASSPHRASE"),
  usePathObfuscation: true,
  batchSave: true,
  batch_size: 50,
  batches_limit: 50,
  useHistory: true,
  disableRequestURI: true,
  customChunkSize: 50,
  syncAfterMerge: false,
  concurrencyOfReadChunksOnline: 100,
  minimumIntervalOfReadChunksOnline: 100,
  handleFilenameCaseSensitive: false,
  doNotUseFixedRevisionForChunks: false,
  settingVersion: 10,
  notifyThresholdOfRemoteStorageSize: 800,
};

const encrypted = encodeURIComponent(
  await encrypt(JSON.stringify(settings), setupPassphrase, false),
);
const setupUri = `obsidian://setuplivesync?settings=${encrypted}`;

if (process.argv.includes("--uri-only")) {
  process.stdout.write(setupUri);
} else {
  process.stdout.write(
    `Setup URI passphrase: ${setupPassphrase}\n${setupUri}\n`,
  );
}
