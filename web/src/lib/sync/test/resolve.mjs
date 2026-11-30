// Node-Auflöser für die Tests: TS-Dateien importieren einander ohne Endung („./hlc“). Next.js löst das selbst auf,
// Node nicht; hier wird „.ts“ ergänzt, wenn die Datei ohne Endung fehlt (wie eval/ts-resolve.mjs).
export async function resolve(specifier, context, next) {
  try {
    return await next(specifier, context);
  } catch (err) {
    if (specifier.startsWith(".") && !/\.[a-z]+$/i.test(specifier)) return next(`${specifier}.ts`, context);
    throw err;
  }
}
