// Read the embedded package as syntax, without evaluating the bundled worker.
import { readFileSync, readdirSync } from 'node:fs';
import ts from 'typescript';

export function embeddedCore() {
  const files = readdirSync('dist/assets').filter(x => /^worker-.*\.js$/.test(x));
  if (files.length !== 1) throw Error('Expected exactly one built worker');
  const js = readFileSync('dist/assets/' + files[0], 'utf8');
  const source = ts.createSourceFile(files[0], js, ts.ScriptTarget.Latest, true, ts.ScriptKind.JS);
  const literal = node => ts.isStringLiteral(node) || ts.isNoSubstitutionTemplateLiteral(node);
  const path = name => name.replace(/^(?:\.\.\/)+/, '');
  const maps = [];
  function visit(node) {
    if (ts.isObjectLiteralExpression(node) && node.properties.length > 1 &&
        node.properties.every(p => ts.isPropertyAssignment(p) && ts.isStringLiteral(p.name) &&
          /^engine_py\/fkgost\/[a-z_]+\.py$/.test(path(p.name.text)))) maps.push(node);
    ts.forEachChild(node, visit);
  }
  visit(source);
  if (maps.length !== 1) throw Error('Expected one Python source map in the worker');
  const map = maps[0];
  let scope = map.parent;
  while (scope && !ts.isBlock(scope) && !ts.isSourceFile(scope)) scope = scope.parent;
  const bindings = new Map();
  for (const statement of scope.statements) {
    if (!ts.isVariableStatement(statement)) continue;
    for (const d of statement.declarationList.declarations) {
      if (ts.isIdentifier(d.name) && d.initializer && literal(d.initializer))
        bindings.set(d.name.text, d.initializer.text);
    }
  }
  const embedded = Object.fromEntries(map.properties.map(p => {
    const value = literal(p.initializer) ? p.initializer.text :
      ts.isIdentifier(p.initializer) ? bindings.get(p.initializer.text) : undefined;
    if (value === undefined) throw Error('Nonliteral worker module: ' + p.name.text);
    return [path(p.name.text), value];
  }));
  const filesOnDisk = readdirSync('engine_py/fkgost').filter(x => x.endsWith('.py')).sort();
  const actual = Object.keys(embedded).map(x => x.split('/').pop()).sort();
  if (JSON.stringify(actual) !== JSON.stringify(filesOnDisk)) throw Error('Different module inventory');
  for (const [file, text] of Object.entries(embedded)) {
    if (readFileSync(file, 'utf8') !== text) throw Error('Source mismatch ' + file);
  }
  return embedded;
}
