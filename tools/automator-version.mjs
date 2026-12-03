import { createRequire } from 'node:module';

const require = createRequire(import.meta.url);
const pkg = require('miniprogram-automator/package.json');
console.log('miniprogram-automator', pkg.version);
