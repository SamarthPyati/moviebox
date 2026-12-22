import type { NextConfig } from 'next';

// Built to plain files that the backend serves, so no Node server runs in normal use. See start.sh.
const config: NextConfig = { output: 'export', trailingSlash: true };

export default config;
