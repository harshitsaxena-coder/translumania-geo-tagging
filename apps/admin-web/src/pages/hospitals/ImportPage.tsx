import { ArrowLeftOutlined, DownloadOutlined, InboxOutlined } from "@ant-design/icons";
import { errorMessage } from "@geo/api-client";
import { useGeo } from "@geo/react-session";
import type { Tone } from "@geo/ui";
import {
  Alert as Banner,
  Button,
  Card,
  Checkbox,
  InputNumber,
  Progress,
  Result,
  Space,
  Steps,
  Table,
  Upload,
  type TableProps,
} from "antd";
import { useRef, useState } from "react";
import { Link } from "react-router";

import { ToneTag } from "../../components/ToneTag";
import { LazyConsoleMap } from "../../components/map/LazyMap";
import type { MapMarker } from "../../components/map/ConsoleMap";
import {
  geocode,
  useApplyImport,
  useCheckImport,
  type ApplyResult,
  type CheckedRow,
  type CheckResult,
  type ImportRow,
} from "./queries";

const MAX_FILE_BYTES = 1_000_000;

const SAMPLE =
  "name,city,state,pincode,address,region,latitude,longitude\r\n" +
  'Ruby Hall Clinic,Pune,Maharashtra,411001,"40, Sassoon Road",West,18.5312,73.8772\r\n' +
  "Jehangir Hospital,Pune,Maharashtra,411001,32 Sassoon Road,West,,\r\n";

const ACTION: Record<CheckedRow["action"], { tone: Tone; label: string }> = {
  new: { tone: "info", label: "New" },
  update: { tone: "warning", label: "Will update" },
  unchanged: { tone: "neutral", label: "Already in the list" },
  error: { tone: "danger", label: "Error" },
};

type Lookup = "found" | "missing" | "failed";

interface Draft {
  checked: CheckedRow;
  lat: number | null;
  lng: number | null;
  lookup?: Lookup;
  matched?: string | null; // the address OpenStreetMap matched
  skip: boolean;
}

const needsLookup = (d: Draft) =>
  d.checked.action !== "error" && !d.checked.has_position && d.lat == null && !d.lookup;

/** Rows worth sending: valid, not skipped, and with something to create or change. */
const toImport = (d: Draft) =>
  d.checked.row != null &&
  d.checked.action !== "error" &&
  !d.skip &&
  (d.checked.action !== "unchanged" || (d.lat != null && d.checked.row.lat == null));

function addressOf(row: ImportRow): string {
  return [row.name, row.address, row.city, row.state, row.pincode].filter(Boolean).join(", ");
}

/** The file's text (FileReader works in every browser we support, and in tests). */
function readText(file: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => {
      resolve(typeof reader.result === "string" ? reader.result : "");
    };
    reader.onerror = () => {
      reject(new Error("The file could not be read"));
    };
    reader.readAsText(file);
  });
}

function saveSample() {
  const url = URL.createObjectURL(new Blob([SAMPLE], { type: "text/csv" }));
  const link = document.createElement("a");
  link.href = url;
  link.download = "hospitals-sample.csv";
  document.body.append(link);
  link.click();
  link.remove();
  URL.revokeObjectURL(url);
}

/** Hospital import (E12-12): upload → check → locate & review on the map → import. */
export default function ImportPage() {
  const { api } = useGeo();
  const check = useCheckImport();
  const apply = useApplyImport();
  const [fileError, setFileError] = useState<string | null>(null);
  const [result, setResult] = useState<CheckResult | null>(null);
  const [drafts, setDrafts] = useState<Draft[]>([]);
  const [done, setDone] = useState<ApplyResult | null>(null);
  const [locating, setLocating] = useState<{ done: number; total: number } | null>(null);
  const [lookupProblem, setLookupProblem] = useState<string | null>(null);
  const stop = useRef<AbortController | null>(null);

  const step = done ? 2 : result ? 1 : 0;

  const start = (text: string) => {
    setFileError(null);
    check.mutate(text, {
      onSuccess: (checked) => {
        setResult(checked);
        setDrafts(
          checked.rows.map((r) => ({
            checked: r,
            lat: r.row?.lat ?? null,
            lng: r.row?.lng ?? null,
            skip: false,
          })),
        );
      },
    });
  };

  const patch = (line: number, changes: Partial<Draft>) =>
    setDrafts((all) => all.map((d) => (d.checked.line === line ? { ...d, ...changes } : d)));

  const locate = async () => {
    const queue = drafts.filter(needsLookup);
    const controller = new AbortController();
    stop.current = controller;
    setLookupProblem(null);
    setLocating({ done: 0, total: queue.length });
    for (const [i, draft] of queue.entries()) {
      const row = draft.checked.row;
      if (controller.signal.aborted || !row) break;
      try {
        const found = await geocode(api, addressOf(row), controller.signal);
        patch(
          draft.checked.line,
          found.found
            ? { lat: found.lat, lng: found.lng, lookup: "found", matched: found.display_name }
            : { lookup: "missing" },
        );
      } catch (error) {
        if (error instanceof DOMException && error.name === "AbortError") break; // Stop
        patch(draft.checked.line, { lookup: "failed" });
        setLookupProblem(
          `${errorMessage(error)} You can type positions, or import without them and add them later.`,
        );
        break;
      }
      setLocating({ done: i + 1, total: queue.length });
    }
    setLocating(null);
    stop.current = null;
  };

  const reset = () => {
    stop.current?.abort();
    setResult(null);
    setDrafts([]);
    setDone(null);
    setLookupProblem(null);
    check.reset();
    apply.reset();
  };

  const selected = drafts.filter(toImport);
  const waiting = drafts.filter(needsLookup).length;

  const markers = drafts.flatMap((d): MapMarker[] => {
    const row = d.checked.row;
    if (d.lat == null || d.lng == null || !row || d.skip) return [];
    const tone = ACTION[d.checked.action].tone;
    return [
      {
        id: String(d.checked.line),
        lat: d.lat,
        lng: d.lng,
        tone: tone === "neutral" ? "success" : tone,
        title: row.name,
        detail: [`Line ${d.checked.line}`, d.matched ?? row.city].join(" · "),
      },
    ];
  });

  const columns: TableProps<Draft>["columns"] = [
    { title: "Line", key: "line", width: 64, render: (_, d) => d.checked.line },
    {
      title: "Hospital",
      key: "hospital",
      render: (_, d) => (
        <div>
          <div className="strong">{d.checked.row?.name ?? d.checked.raw.name ?? "—"}</div>
          <div className="muted-small">{d.checked.row?.city ?? d.checked.raw.city ?? ""}</div>
        </div>
      ),
    },
    {
      title: "What happens",
      key: "action",
      width: 230,
      render: (_, d) => (
        <div>
          <ToneTag tone={ACTION[d.checked.action].tone}>{ACTION[d.checked.action].label}</ToneTag>
          {d.checked.errors.length > 0 && (
            <div className="muted-small error-text">{d.checked.errors.join("; ")}</div>
          )}
          {d.checked.action === "update" && (
            <div className="muted-small">Changes: {d.checked.changes.join(", ")}</div>
          )}
        </div>
      ),
    },
    {
      title: "Position",
      key: "position",
      width: 330,
      render: (_, d) =>
        d.checked.action === "error" ? (
          "—"
        ) : d.checked.has_position && d.lat == null ? (
          <span className="muted-small">Already on the map</span>
        ) : (
          <div>
            <Space size={4}>
              <InputNumber
                aria-label={`Latitude, line ${d.checked.line}`}
                size="small"
                min={-90}
                max={90}
                step={0.0001}
                value={d.lat}
                placeholder="Latitude"
                onChange={(v) => patch(d.checked.line, { lat: v })}
                style={{ width: 110 }}
              />
              <InputNumber
                aria-label={`Longitude, line ${d.checked.line}`}
                size="small"
                min={-180}
                max={180}
                step={0.0001}
                value={d.lng}
                placeholder="Longitude"
                onChange={(v) => patch(d.checked.line, { lng: v })}
                style={{ width: 110 }}
              />
            </Space>
            <div className="muted-small">
              {d.lookup === "found" && `Found: ${d.matched ?? ""}`}
              {d.lookup === "missing" && "Not found: type it, or import without a position"}
              {d.lookup === "failed" && "Lookup failed"}
              {!d.lookup && d.lat == null && "Not looked up yet"}
            </div>
          </div>
        ),
    },
    {
      title: "Skip",
      key: "skip",
      width: 64,
      render: (_, d) =>
        d.checked.action === "error" ? null : (
          <Checkbox
            aria-label={`Skip line ${d.checked.line}`}
            checked={d.skip}
            onChange={(e) => patch(d.checked.line, { skip: e.target.checked })}
          />
        ),
    },
  ];

  const pairsOk = selected.every((d) => (d.lat == null) === (d.lng == null));

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <Link to="/hospitals" className="back-link">
            <ArrowLeftOutlined /> Hospitals
          </Link>
          <h1>Import hospitals</h1>
          <p>Add or update hospitals from the client&apos;s list (CSV). Nothing is deleted.</p>
        </div>
      </header>
      <Steps
        current={step}
        items={[
          { title: "Upload the file" },
          { title: "Check, locate and review" },
          { title: "Imported" },
        ]}
        style={{ marginBottom: 24, maxWidth: 720 }}
      />

      {step === 0 && (
        <Card>
          <Upload.Dragger
            accept=".csv,text/csv"
            multiple={false}
            showUploadList={false}
            disabled={check.isPending}
            beforeUpload={(file) => {
              if (file.size > MAX_FILE_BYTES) {
                setFileError("The file is larger than 1 MB. Split it into smaller files.");
              } else {
                readText(file).then(start, (e: unknown) => {
                  setFileError(errorMessage(e));
                });
              }
              return false; // read in the browser; nothing is uploaded until checked
            }}
          >
            <p className="ant-upload-drag-icon">
              <InboxOutlined />
            </p>
            <p className="ant-upload-text">
              {check.isPending ? "Checking the file…" : "Choose or drop the CSV file"}
            </p>
            <p className="ant-upload-hint">
              Columns: name, city (required); state, pincode, address, region, latitude, longitude.
              Up to 2,000 hospitals.
            </p>
          </Upload.Dragger>
          <Space style={{ marginTop: 16 }} wrap>
            <Button icon={<DownloadOutlined />} onClick={saveSample}>
              Download a sample file
            </Button>
          </Space>
          {(fileError ?? check.error) && (
            <Banner
              type="error"
              showIcon
              title={fileError ?? errorMessage(check.error)}
              style={{ marginTop: 16 }}
            />
          )}
        </Card>
      )}

      {step === 1 && result && (
        <Space orientation="vertical" size={16} style={{ width: "100%" }}>
          <Card>
            <Space wrap size={12}>
              <ToneTag tone="info">{result.counts.new ?? 0} new</ToneTag>
              <ToneTag tone="warning">{result.counts.update ?? 0} will update</ToneTag>
              <ToneTag tone="neutral">{result.counts.unchanged ?? 0} already in the list</ToneTag>
              <ToneTag tone="danger">{result.counts.error ?? 0} with errors</ToneTag>
            </Space>
            {result.ignored_columns.length > 0 && (
              <p className="muted-small" style={{ marginTop: 12 }}>
                Columns not used: {result.ignored_columns.join(", ")}.
              </p>
            )}
            {(result.counts.error ?? 0) > 0 && (
              <p className="muted-small" style={{ marginTop: 8 }}>
                Rows with errors are left out. Fix them in the file and import it again.
              </p>
            )}
            <Space wrap style={{ marginTop: 12 }}>
              {locating ? (
                <>
                  <Progress
                    percent={Math.round((locating.done / Math.max(locating.total, 1)) * 100)}
                    style={{ width: 240 }}
                    aria-label="Finding positions"
                  />
                  <span className="muted-small">
                    {locating.done} of {locating.total} (about 1 per second)
                  </span>
                  <Button onClick={() => stop.current?.abort()}>Stop</Button>
                </>
              ) : (
                <Button disabled={waiting === 0} onClick={() => void locate()}>
                  Find positions{waiting ? ` (${waiting})` : ""}
                </Button>
              )}
            </Space>
            {lookupProblem && (
              <Banner type="warning" showIcon title={lookupProblem} style={{ marginTop: 12 }} />
            )}
          </Card>

          <Card title="On the map">
            <LazyConsoleMap
              label="Map of the hospitals in the file"
              markers={markers}
              height={380}
            />
          </Card>

          <Card styles={{ body: { padding: 0 } }}>
            <Table<Draft>
              rowKey={(d) => d.checked.line}
              columns={columns}
              dataSource={drafts}
              pagination={{ pageSize: 50, showSizeChanger: false, hideOnSinglePage: true }}
              scroll={{ x: 900 }}
            />
          </Card>

          {apply.error && <Banner type="error" showIcon title={errorMessage(apply.error)} />}
          {!pairsOk && (
            <Banner
              type="warning"
              showIcon
              title="Enter both latitude and longitude, or neither."
            />
          )}
          <Space wrap>
            <Button
              type="primary"
              disabled={selected.length === 0 || !pairsOk || locating !== null}
              loading={apply.isPending}
              onClick={() =>
                apply.mutate(
                  selected.flatMap((d) =>
                    d.checked.row ? [{ ...d.checked.row, lat: d.lat, lng: d.lng }] : [],
                  ),
                  { onSuccess: setDone },
                )
              }
            >
              Import {selected.length} hospital{selected.length === 1 ? "" : "s"}
            </Button>
            <Button onClick={reset}>Choose another file</Button>
          </Space>
        </Space>
      )}

      {step === 2 && done && (
        <Card>
          <Result
            status="success"
            title="Hospitals imported"
            subTitle={`${done.created} added, ${done.updated} updated, ${done.unchanged} already up to date.`}
            extra={[
              <Link key="list" to="/hospitals">
                <Button type="primary">See hospitals</Button>
              </Link>,
              <Button key="again" onClick={reset}>
                Import another file
              </Button>,
            ]}
          />
        </Card>
      )}
    </div>
  );
}
