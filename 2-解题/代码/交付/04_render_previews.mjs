// 任务011：渲染各工作表头部与末尾局部预览，用于人工核查裁切与科学计数显示。
// 只读已导出的 xlsx，不修改工作簿。

import fs from "node:fs/promises";
import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";

const BASE = "D:/CodexProject/3-高教社杯数模竞赛";
const OUT = `${BASE}/2-解题/结果/正式Excel`;
const AUX = `${OUT}/辅助`;
const PREV = `${AUX}/预览`;

const SHEETS = [
  { file: "result1.xlsx", sheet: "温度", cols: 22 },
  { file: "result1.xlsx", sheet: "水分浓度", cols: 22 },
  { file: "result2.xlsx", sheet: "温度", cols: 22 },
  { file: "result2.xlsx", sheet: "水分浓度", cols: 22 },
  { file: "result3.xlsx", sheet: "Sheet1", cols: 22 },
  { file: "result4.xlsx", sheet: "Sheet1", cols: 23 },
];

function colLetter(n) {
  let s = "";
  while (n > 0) { const r = (n - 1) % 26; s = String.fromCharCode(65 + r) + s; n = (n - 1 - r) / 26; }
  return s;
}

await fs.mkdir(PREV, { recursive: true });
const made = [];

for (const spec of SHEETS) {
  const input = await FileBlob.load(`${OUT}/${spec.file}`);
  const workbook = await SpreadsheetFile.importXlsx(input);
  const sheet = workbook.worksheets.getItem(spec.sheet);
  const lastCol = colLetter(spec.cols);
  const lastRow = sheet.getUsedRange(true).rowCount;

  const headRange = `A1:${lastCol}6`;
  const tailStart = Math.max(1, lastRow - 5);
  const tailRange = `A${tailStart}:${lastCol}${lastRow}`;

  for (const [tag, range] of [["head", headRange], ["tail", tailRange]]) {
    const png = await workbook.render({ sheetName: spec.sheet, range, scale: 2, format: "png" });
    const name = `${spec.file.replace(".xlsx", "")}_${spec.sheet}_${tag}.png`;
    await fs.writeFile(`${PREV}/${name}`, new Uint8Array(await png.arrayBuffer()));
    made.push({ 文件: spec.file, 工作表: spec.sheet, 位置: tag, 范围: range, 预览: `辅助/预览/${name}` });
  }
}

await fs.writeFile(`${AUX}/_preview_report.json`, JSON.stringify({ 预览: made }, null, 1), "utf8");
console.log(`已渲染 ${made.length} 张预览 -> 辅助/预览/`);
