// Loaded into the Node of HyperFrames (`--import`): notes each port it listens on, so that the
// proxy of the render lets Chrome reach that server and no other one of this machine.
import { appendFileSync } from "node:fs";
import net from "node:net";

const file = process.env.MCC_LISTEN_PORTS;
const listen = net.Server.prototype.listen;
net.Server.prototype.listen = function (...args) {
  // Before the callback of `listen`: the port is written before anything is asked of it.
  this.once("listening", () => {
    const address = this.address();
    if (file && address && typeof address === "object") appendFileSync(file, `${address.port}\n`);
  });
  return listen.apply(this, args);
};
