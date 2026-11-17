import { DownloadOutlined, PrinterOutlined } from "@ant-design/icons";
import { errorMessage } from "@geo/api-client";
import { Alert, Button, Checkbox, Form, Input, InputNumber, Modal, Space } from "antd";
import { useEffect, useState } from "react";
import { createPortal } from "react-dom";
import { useBlocker } from "react-router";

import { batchCsv, batchFileName, useCreateTagBatch, type TagBatch } from "./queries";

interface Props {
  open: boolean;
  onClose: () => void;
}

/**
 * Create a batch of tags. The tag URLs exist only in the API response, so after creation the
 * CSV stays on screen and the dialog can't be closed (nor the page left) until the admin
 * confirms the file is saved.
 */
export function CreateTagsModal({ open, onClose }: Props) {
  const create = useCreateTagBatch();
  const [batch, setBatch] = useState<TagBatch | null>(null);
  const [saved, setSaved] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [form] = Form.useForm<{ count: number }>();
  const unsaved = batch !== null && !saved;

  // Browser close / reload / typed URL.
  useEffect(() => {
    if (!unsaved) return;
    const warn = (event: BeforeUnloadEvent) => {
      event.preventDefault();
    };
    window.addEventListener("beforeunload", warn);
    return () => {
      window.removeEventListener("beforeunload", warn);
    };
  }, [unsaved]);

  // In-app navigation (sidebar, back button).
  const blocker = useBlocker(unsaved);

  const reset = () => {
    setBatch(null);
    setSaved(false);
    setError(null);
    form.resetFields();
  };

  const close = () => {
    if (unsaved) return;
    reset();
    onClose();
  };

  const onFinish = async ({ count }: { count: number }) => {
    setError(null);
    try {
      setBatch(await create.mutateAsync(count));
    } catch (err) {
      setError(errorMessage(err));
    }
  };

  const download = () => {
    if (!batch) return;
    const url = URL.createObjectURL(new Blob([batchCsv(batch)], { type: "text/csv" }));
    const link = document.createElement("a");
    link.href = url;
    link.download = batchFileName(batch);
    link.click();
    URL.revokeObjectURL(url);
  };

  const printLabels = () => {
    document.body.classList.add("printing-labels");
    const done = () => {
      document.body.classList.remove("printing-labels");
      window.removeEventListener("afterprint", done);
    };
    window.addEventListener("afterprint", done);
    window.print();
  };

  return (
    <>
      <Modal
        title={batch ? `Tags ${batch.first_code} – ${batch.last_code} created` : "Create tags"}
        open={open}
        width={batch ? 720 : 480}
        onCancel={close}
        closable={!unsaved}
        mask={{ closable: !unsaved }}
        keyboard={!unsaved}
        destroyOnHidden
        footer={
          batch ? (
            <Button type="primary" disabled={!saved} onClick={close}>
              Done
            </Button>
          ) : (
            <Space>
              <Button onClick={close}>Cancel</Button>
              <Button type="primary" loading={create.isPending} onClick={() => form.submit()}>
                Create tags
              </Button>
            </Space>
          )
        }
      >
        {batch ? (
          <Space orientation="vertical" size={12} style={{ width: "100%" }}>
            {batch.test_tags && (
              <Alert
                type="warning"
                showIcon
                title="Test tags"
                description={`These URLs point to ${batch.tag_base_url}. Label the tags TEST and never install them on consoles.`}
              />
            )}
            <Alert
              type="error"
              showIcon
              title="Save this file now. It is the only copy of the tag URLs."
              description="The URLs can't be shown again. If the file is lost, revoke these tags and create new ones. Keep it private and delete it once the tags are written and locked."
            />
            <Input.TextArea
              aria-label="Tag CSV"
              readOnly
              value={batchCsv(batch)}
              autoSize={{ minRows: 4, maxRows: 10 }}
              style={{ fontFamily: "ui-monospace, Menlo, monospace", fontSize: 12 }}
            />
            <Space wrap>
              <Button icon={<DownloadOutlined />} onClick={download}>
                Download CSV
              </Button>
              <Button icon={<PrinterOutlined />} onClick={printLabels}>
                Print labels
              </Button>
            </Space>
            <Checkbox checked={saved} onChange={(e) => setSaved(e.target.checked)}>
              I have saved the file
            </Checkbox>
          </Space>
        ) : (
          <Form
            form={form}
            layout="vertical"
            onFinish={onFinish}
            initialValues={{ count: 10 }}
            requiredMark={false}
          >
            <p style={{ color: "#475467" }}>
              New tags start unassigned. Sales staff link each one to a console by tapping it during
              registration.
            </p>
            {error && <Alert type="error" title={error} showIcon style={{ marginBottom: 12 }} />}
            <Form.Item
              label="Number of tags"
              name="count"
              rules={[
                { required: true, message: "Enter how many tags to create" },
                { type: "number", min: 1, max: 500, message: "1 to 500 tags per batch" },
              ]}
            >
              <InputNumber min={1} max={500} precision={0} style={{ width: 160 }} autoFocus />
            </Form.Item>
          </Form>
        )}
      </Modal>

      <Modal
        title="Leave without saving the tag file?"
        open={blocker.state === "blocked"}
        okText="Leave anyway"
        okButtonProps={{ danger: true }}
        cancelText="Stay"
        onOk={() => blocker.proceed?.()}
        onCancel={() => blocker.reset?.()}
      >
        The tag URLs can't be shown again. Download the CSV first, or the tags will have to be
        revoked and created again.
      </Modal>

      {batch &&
        createPortal(
          <div id="label-sheet" aria-hidden="true">
            {batch.tags.map((t) => (
              <div key={t.id} className="label">
                {batch.test_tags && <span className="label-test">TEST</span>}
                {t.code}
              </div>
            ))}
          </div>,
          document.body,
        )}
    </>
  );
}
