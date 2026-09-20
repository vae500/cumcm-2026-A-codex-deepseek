// 任务011：按赛题模板生成 result1.xlsx ~ result4.xlsx。
//
// 做法：导入原始模板 → 展开表头省略号 → 覆盖写入数据 → 设置数值格式 → 导出。
// 数据来自 01_prepare_json.py 生成的 JSON 中间文件，不重新求解。
// 数值以完整精度写入单元格，显示格式为 0.0000（显示四位不等于精度四位）。

import fs from "node:fs/promises";
import { FileBlob, SpreadsheetFile } from "@oai/artifact-tool";

const BASE = "D:/CodexProject/3-高教社杯数模竞赛";
const AUX = `${BASE}/2-解题/结果/正式Excel/辅助`;
const TPL = `${BASE}/1-赛题/CUMCM2026Problems/A题/附件/附件3`;
const OUT = `${BASE}/2-解题/结果/正式Excel`;

const FMT_VALUE = "0.0000";
const FMT_TIME = "0";

const JOBS = [
  { out: "result1.xlsx", tpl: "result1.xlsx",
    sheets: [{ name: "温度", json: "result1_温度.json" },
             { name: "水分浓度", json: "result1_水分浓度.json" }] },
  { out: "result2.xlsx", tpl: "result2.xlsx",
    sheets: [{ name: "温度", json: "result2_温度.json" },
             { name: "水分浓度", json: "result2_水分浓度.json" }] },
  { out: "result3.xlsx", tpl: "result3.xlsx",
    sheets: [{ name: "Sheet1", json: "result3_水分浓度.json" }] },
  { out: "result4.xlsx", tpl: "result4.xlsx",
    sheets: [{ name: "Sheet1", json: "result4_水分浓度.json" }] },
];

const report = { 生成: [], 说明: "由模板导入后写入，保留模板工作表名与表头首列文本" };

function colLetter(n) {          // 1 -> A
  let s = "";
  while (n > 0) { const r = (n - 1) % 26; s = String.fromCharCode(65 + r) + s; n = (n - 1 - r) / 26; }
  return s;
}

for (const job of JOBS) {
  const input = await FileBlob.load(`${TPL}/${job.tpl}`);
  const workbook = await SpreadsheetFile.importXlsx(input);

  for (const sheetSpec of job.sheets) {
    const payload = JSON.parse(await fs.readFile(`${AUX}/${sheetSpec.json}`, "utf8"));
    const sheet = workbook.worksheets.getItem(sheetSpec.name);
    const header = payload.表头;
    const rows = payload.行;
    const nCols = header.length;
    const nRows = rows.length;
    const lastCol = colLetter(nCols);
    const lastRow = nRows + 1;                       // 数据从第 2 行开始

    // 表头（模板首列文本保持原样，省略号列展开为实际距离）
    sheet.getRange(`A1:${lastCol}1`).values = [header];

    // 数据：整块写入。null → 空单元格（Q4 域外）
    sheet.getRange(`A2:${lastCol}${lastRow}`).values = rows;

    // 数值格式：时间列整数显示，结果列四位小数（值仍为完整精度）
    sheet.getRange(`A2:A${lastRow}`).setNumberFormat(FMT_TIME);
    if (nCols > 1) {
      sheet.getRange(`B2:${lastCol}${lastRow}`).setNumberFormat(FMT_VALUE);
    }
    // 表头首列文本沿用模板；其余表头为数值
    report.生成.push({
      文件: job.out, 工作表: sheetSpec.name, 行数: nRows, 列数: nCols,
      数据区: `A2:${lastCol}${lastRow}`, 末列: lastCol,
    });
  }

  workbook.recalculate();
  const output = await SpreadsheetFile.exportXlsx(workbook);
  await fs.mkdir(OUT, { recursive: true });
  await output.save(`${OUT}/${job.out}`);
  console.log(`已导出 ${job.out}`);
}

await fs.writeFile(`${AUX}/_build_report.json`,
  JSON.stringify(report, null, 1), "utf8");
console.log("生成报告已写入 _build_report.json");
