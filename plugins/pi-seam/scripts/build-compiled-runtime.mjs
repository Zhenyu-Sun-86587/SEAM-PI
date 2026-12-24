import { fileURLToPath } from 'node:url'
import { build } from 'esbuild'

await build({
  absWorkingDir: fileURLToPath(new URL('../', import.meta.url)),
  entryPoints: ['src/workflow/compiled-runtime.ts'],
  outfile: 'dist/workflow/compiled-runtime.bundle.js',
  bundle: true, platform: 'neutral', format: 'iife', globalName: 'SeamCompiledRuntime', target: 'es2023',
})
