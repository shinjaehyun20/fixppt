"use strict";

const byId = id => document.getElementById(id);
const filePicker = byId("file");
const dropArea = byId("drop-area");
const rules = [...document.querySelectorAll('input[name="rule"]')];
const pptxType = "application/vnd.openxmlformats-officedocument.presentationml.presentation";
const initialPrompt = byId("empty").textContent;
let source = null;
let findings = null;
let allowed = new Set();
let busy = false;
let grouped = false;

function status(message = "", error = false) {
  byId("status").classList.toggle("error", error);
  byId("status").textContent = message;
}

function enabledRules() {
  return rules.filter(box => box.checked && allowed.has(box.value)).map(box => box.value);
}

function updateControls() {
  filePicker.disabled = busy;
  for (const box of rules) box.disabled = busy || !allowed.has(box.value);
  byId("scan").disabled = busy || !source || enabledRules().length === 0;
  const active = new Set((findings || []).map(item => item.rule_id));
  byId("merge").disabled = busy || !active.has("R2");
  byId("purge").disabled = busy || !active.has("R3");
  const chosen = active.has("R1") || byId("merge").checked || byId("purge").checked;
  byId("download").disabled = busy || findings === null || (active.size > 0 && !chosen);
  byId("fix-options").hidden = active.size === 0;
  byId("fix-help").textContent = active.has("R1") ? "R1 그림자 제거는 자동으로 적용됩니다."
    : (active.size && !chosen ? "수정본에 적용할 옵션을 선택해 주세요." : "");
  byId("download-label").textContent = active.size ? "수정본 다운로드" : "검사한 파일 다운로드";
}

function resetResults() {
  findings = null;
  byId("empty").textContent = initialPrompt;
  byId("empty").hidden = false;
  byId("result-content").hidden = true;
  byId("findings").replaceChildren();
  byId("result-file").textContent = "";
  byId("total").hidden = true;
  byId("merge").checked = false;
  byId("purge").checked = false;
  status();
  updateControls();
}

function selectFile(file) {
  if (busy || !file) return;
  source = null;
  resetResults();
  byId("file-title").textContent = "PPTX 파일을 여기에 놓으세요";
  byId("file-info").textContent = ".pptx · 최대 32 MiB";
  byId("browse").textContent = "파일 선택";
  if (!/\.pptx$/i.test(file.name) || !file.size || file.size > 32 * 1024 ** 2) {
    status("32 MiB 이하의 비어 있지 않은 .pptx 파일을 선택해 주세요.", true);
    filePicker.value = "";
    return;
  }
  source = file;
  byId("file-title").textContent = file.name;
  byId("file-info").textContent = file.size < 1024 ** 2
    ? Math.ceil(file.size / 1024) + " KiB"
    : (file.size / 1024 ** 2).toFixed(1) + " MiB";
  byId("browse").textContent = "파일 변경";
  status("파일이 준비되었습니다.");
  updateControls();
}

filePicker.addEventListener("change", () => selectFile(filePicker.files[0]));
for (const box of rules) box.addEventListener("change", resetResults);
for (const name of ["dragenter", "dragover"]) {
  dropArea.addEventListener(name, event => {
    event.preventDefault();
    if (!busy) dropArea.classList.add("dragging");
  });
}
dropArea.addEventListener("dragleave", event => {
  if (!dropArea.contains(event.relatedTarget)) dropArea.classList.remove("dragging");
});
dropArea.addEventListener("drop", event => {
  event.preventDefault();
  dropArea.classList.remove("dragging");
  if (busy) return;
  if (event.dataTransfer.files.length !== 1) {
    status("검사할 PPTX 파일 한 개를 선택해 주세요.", true);
    return;
  }
  selectFile(event.dataTransfer.files[0]);
});

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content != null) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function makeTable(items) {
  const table = element("table");
  const header = table.createTHead().insertRow();
  for (const name of ["슬라이드", "규칙", "도형 ID · 이름", "텍스트", "심각도", "설명"]) {
    const cell = element("th", name);
    cell.scope = "col";
    header.append(cell);
  }
  const body = table.createTBody();
  const severity = {error: "오류", warning: "경고", info: "정보"};
  for (const item of items) {
    const row = body.insertRow();
    row.insertCell().textContent = item.slide;
    row.insertCell().append(element("span", item.rule_id, "rule-code " + item.rule_id.toLowerCase()));
    const location = [item.shape_id ? "#" + item.shape_id : "", item.shape_name].filter(Boolean);
    const idCell = row.insertCell();
    idCell.textContent = location.join(" ") || item.part || "—";
    if (item.related_ids?.length) idCell.append(element("div", "관련 ID " + item.related_ids.join(", ")));
    row.insertCell().textContent = item.text || "—";
    row.insertCell().textContent = severity[item.severity] || item.severity;
    row.insertCell().textContent = item.message;
  }
  const scroll = element("div", null, "table-scroll");
  scroll.append(table);
  return scroll;
}

function render() {
  const selected = byId("slide-filter").value;
  const listed = findings.filter(item => !selected || String(item.slide) === selected);
  const target = byId("findings");
  target.replaceChildren();
  byId("list-view").setAttribute("aria-pressed", String(!grouped));
  byId("slide-view").setAttribute("aria-pressed", String(grouped));
  if (!listed.length) return;
  if (!grouped) {
    target.append(makeTable(listed));
    return;
  }
  const slides = new Map();
  for (const item of listed) {
    if (!slides.has(item.slide)) slides.set(item.slide, []);
    slides.get(item.slide).push(item);
  }
  for (const [slide, entries] of slides) {
    const section = element("section");
    section.append(element("h3", "슬라이드 " + slide + " · " + entries.length + "건", "slide-heading"));
    section.append(makeTable(entries));
    target.append(section);
  }
}

function showResults(items) {
  findings = items;
  const filter = byId("slide-filter");
  filter.replaceChildren(new Option("전체", ""));
  const slides = [...new Set(items.map(item => item.slide))].sort((a, b) => a - b);
  for (const slide of slides) filter.add(new Option(slide + "번", String(slide)));
  byId("total").textContent = items.length + "건";
  byId("total").hidden = false;
  byId("result-file").textContent = source.name;
  byId("result-content").hidden = false;
  byId("empty").hidden = items.length > 0;
  byId("empty").textContent = "선택한 규칙에서 위반 항목을 발견하지 못했습니다.";
  document.querySelector(".toolbar").hidden = items.length === 0;
  render();
  byId("results-heading").focus();
}

byId("slide-filter").addEventListener("change", render);
byId("list-view").addEventListener("click", () => { grouped = false; render(); });
byId("slide-view").addEventListener("click", () => { grouped = true; render(); });

async function processFile(action) {
  if (busy || !source || !enabledRules().length) return;
  const scanning = action === "scan";
  if (scanning) resetResults();
  busy = true;
  const params = new URLSearchParams({rules: enabledRules().join(",")});
  if (!scanning) {
    params.set("merge", byId("merge").checked ? "1" : "0");
    params.set("purge", byId("purge").checked ? "1" : "0");
  }
  updateControls();
  status(scanning ? "파일을 검사하고 있습니다…" : "수정본을 만들고 있습니다…");
  try {
    const response = await fetch("/api/" + action + "?" + params, {
      method: "POST", headers: {"Content-Type": pptxType}, body: source
    });
    if (!response.ok) {
      const message = await response.json();
      throw new Error(message.error || "요청을 처리하지 못했습니다.");
    }
    if (scanning) {
      const data = await response.json();
      showResults(data.findings);
      status("검사를 마쳤습니다. 위반 " + findings.length + "건.");
    } else {
      const url = URL.createObjectURL(await response.blob());
      const link = element("a");
      link.href = url;
      link.download = source.name.replace(/\.pptx$/i, "-fixed.pptx");
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 30000);
      status("수정본 다운로드를 시작했습니다.");
    }
  } catch (error) {
    status(error instanceof TypeError ? "로컬 서버에 연결할 수 없습니다." : error.message, true);
  } finally {
    busy = false;
    updateControls();
  }
}

byId("scan-form").addEventListener("submit", event => {
  event.preventDefault();
  processFile("scan");
});
byId("download").addEventListener("click", () => processFile("fix"));
byId("merge").addEventListener("change", updateControls);
byId("purge").addEventListener("change", updateControls);

async function loadRules() {
  updateControls();
  try {
    const response = await fetch("/api/config");
    if (!response.ok) throw new Error();
    const config = await response.json();
    allowed = new Set(config.enabled);
    for (const box of rules) {
      box.checked = allowed.has(box.value);
      if (!box.checked) box.closest("label").title = "설정 파일에서 비활성화한 규칙";
    }
    if (!allowed.size) status("설정 파일에서 검사할 규칙을 하나 이상 활성화해 주세요.", true);
    updateControls();
  } catch {
    status("규칙 설정을 불러올 수 없습니다. 로컬 서버 연결을 확인해 주세요.", true);
  }
}
loadRules();
