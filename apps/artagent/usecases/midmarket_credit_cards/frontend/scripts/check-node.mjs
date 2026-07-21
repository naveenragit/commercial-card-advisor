const [major] = process.versions.node.split(".").map(Number);

if (major !== 24) {
  console.error(`Node 24 is required; received ${process.version}.`);
  process.exit(1);
}

console.log(`Node compatibility check passed: ${process.version}`);