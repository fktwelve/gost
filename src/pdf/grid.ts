import { OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFPageProxy, TextItem } from 'pdfjs-dist/types/src/display/api';

type Edge = { at: number; start: number; end: number };
const near = (a: number, b: number) => Math.abs(a - b) < 1;
const coordinates = (edges: Edge[]) => edges.map(edge => edge.at).sort((a, b) => a - b)
  .filter((at, i, values) => !i || !near(at, values[i - 1]));

// Only complete, axis-aligned grids with unambiguous text positions become tables.
export function ruledGrid(operators: Awaited<ReturnType<PDFPageProxy['getOperatorList']>>, items: TextItem[]) {
  const horizontal: Edge[] = [];
  const vertical: Edge[] = [];
  for (const [i, op] of operators.fnArray.entries()) {
    if (op === OPS.transform || op === OPS.paintFormXObjectBegin) return;
    if (op !== OPS.constructPath) continue;
    const [paint, [path]] = operators.argsArray[i];
    if (paint !== OPS.stroke || !path) return;
    let x = 0, y = 0, startX = 0, startY = 0;
    for (let j = 0; j < path.length;) {
      const command = path[j++];
      if (command === 0) {
        x = startX = path[j++];
        y = startY = path[j++];
        continue;
      }
      if (command !== 1 && command !== 4) return;
      const nextX = command === 1 ? path[j++] : startX;
      const nextY = command === 1 ? path[j++] : startY;
      if (near(y, nextY) && !near(x, nextX)) {
        horizontal.push({ at: y, start: Math.min(x, nextX), end: Math.max(x, nextX) });
      } else if (near(x, nextX) && !near(y, nextY)) {
        vertical.push({ at: x, start: Math.min(y, nextY), end: Math.max(y, nextY) });
      } else if (!near(x, nextX) || !near(y, nextY)) return;
      x = nextX;
      y = nextY;
    }
  }
  const xs = coordinates(vertical);
  const ys = coordinates(horizontal);
  if (xs.length < 3 || xs.length > 21 || ys.length < 3 || ys.length > 101) return;
  const left = xs[0], right = xs[xs.length - 1], bottom = ys[0], top = ys[ys.length - 1];
  if (!horizontal.every(edge => near(edge.start, left) && near(edge.end, right)) ||
      !vertical.every(edge => near(edge.start, bottom) && near(edge.end, top))) return;
  const cells: TextItem[][][] = Array.from({ length: ys.length - 1 },
    () => Array.from({ length: xs.length - 1 }, () => []));
  for (const item of items) {
    if (!item.str.trim()) continue;
    const x = item.transform[4];
    const y = item.transform[5];
    if (y > top || y < bottom) continue;
    const col = xs.findIndex((edge, i) => i > 0 && x >= xs[i - 1] && x + item.width <= edge + .5) - 1;
    const row = ys.findIndex((edge, i) => i > 0 && y > ys[i - 1] && y < edge) - 1;
    if (col < 0 || row < 0 || y + item.height > ys[row + 1] + 1) return;
    cells[row][col].push(item);
  }
  if (cells.some(row => row.filter(cell => cell.length).length < 2)) return;
  const rows = cells.reverse().map(row => row.map(cell => cell
    .sort((a, b) => b.transform[5] - a.transform[5] || a.transform[4] - b.transform[4])
    .map(item => item.str.trim()).join(' ')));
  return { rows, top, bottom, widths: xs.slice(1).map((edge, i) => Math.round((edge - xs[i]) * 20)) };
}
