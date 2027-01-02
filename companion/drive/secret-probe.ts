// SPDX-License-Identifier: GPL-3.0-or-later
// Follow the upstream SecretsSessionStore Bun.secrets calls, using only
// an unrelated synthetic service/name. Never touch the real CLI entry.
const service = "io.github.izbhle.pdesktop.synthetic-readiness";
const name = "fixture";
const op = process.argv[2];
try {
  if (op === "set" || op === "equal") {
    const value = (await Bun.stdin.text()).trim();
    if (value.length < 32) throw new Error("input");
    if (op === "set") await Bun.secrets.set({service,name,value});
    else if (await Bun.secrets.get({service,name}) !== value) throw new Error("mismatch");
  } else if (op === "absent") {
    if (await Bun.secrets.get({service,name}) !== null) throw new Error("unexpected value");
  } else if (op === "delete") {
    await Bun.secrets.delete({service,name});
  } else throw new Error("operation");
  console.log("SECRET_OK");
} catch {
  // Do not expose failures that may contain credential or filesystem details.
  console.log("SECRET_BLOCKED");
  process.exitCode = 3;
}
