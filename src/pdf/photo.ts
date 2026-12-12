import { OPS } from 'pdfjs-dist/legacy/build/pdf.mjs';
import type { PDFPageProxy } from 'pdfjs-dist/types/src/display/api';

type Matrix = [number, number, number, number, number, number];

function compose([a, b, c, d, x, y]: Matrix, [e, f, g, h, u, v]: Matrix): Matrix {
  return [a*e+c*f, b*e+d*f, a*g+c*h, b*g+d*h, a*u+c*v+x, b*u+d*v+y];
}

export function singlePhoto(operators: Awaited<ReturnType<PDFPageProxy['getOperatorList']>>) {
  let matrix: Matrix = [1, 0, 0, 1, 0, 0];
  const stack: Matrix[] = [];
  let region: { left: number; bottom: number; right: number; top: number } | undefined;
  for (const [i, op] of operators.fnArray.entries()) {
    if (op === OPS.save) stack.push(matrix);
    if (op === OPS.restore) matrix = stack.pop() ?? matrix;
    if (op === OPS.transform) matrix = compose(matrix, operators.argsArray[i] as Matrix);
    if (op === OPS.paintFormXObjectBegin || op === OPS.constructPath || op === OPS.shadingFill) return;
    if (op === OPS.paintImageXObject || op === OPS.paintInlineImageXObject) {
      const [width, skewY, skewX, height, x, y] = matrix;
      if (region || skewX || skewY || width < 24 || height < 24) return;
      region = { left: x, bottom: y, right: x + width, top: y + height };
    }
  }
  return region;
}
