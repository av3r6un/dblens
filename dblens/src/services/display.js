export function display(cell) {
  if (cell.type === "null") return "NULL";
  if (cell.type === "text" && cell.value === "") return '""';
  if (cell.bytes !== undefined)
    return (
      cell.bytes.toLocaleString() +
      " B · 0x" +
      cell.value +
      (cell.truncated ? "…" : "")
    );
  return cell.value.replaceAll("\0", "␀") + (cell.truncated ? "…" : "");
}
export function operators(column) {
  return column?.mapping === "text"
    ? ["contains", "eq", "null"]
    : ["eq", "lt", "gt", "null"];
}
