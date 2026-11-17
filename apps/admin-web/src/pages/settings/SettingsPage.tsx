import { errorMessage } from "@geo/api-client";
import { formatDateTime } from "@geo/ui";
import {
  Alert as Banner,
  App,
  Button,
  Card,
  Form,
  InputNumber,
  Select,
  Skeleton,
  Space,
  Switch,
} from "antd";
import { useState, type ReactNode } from "react";

import { ExtraQuestionsFields } from "./ExtraQuestions";
import { prepareExtraFields } from "./questionForm";
import { useSaveSettings, useSettings, type Section, type Settings } from "./queries";

const SEVERITY_OPTIONS = [
  { value: "REVIEW", label: "Needs review and exceptions" },
  { value: "EXCEPTION", label: "Exceptions only" },
];

interface NumberFieldProps {
  section: Section;
  field: string;
  label: string;
  help: string;
  min: number;
  max: number;
  unit?: string;
  step?: number;
}

function NumberField({ section, field, label, help, min, max, unit, step = 1 }: NumberFieldProps) {
  return (
    <Form.Item
      name={[section, field]}
      label={label}
      extra={help}
      rules={[
        { required: true, message: "Enter a value" },
        {
          type: "number",
          min,
          max,
          message: `Between ${min.toLocaleString("en-IN")} and ${max.toLocaleString("en-IN")}`,
        },
      ]}
    >
      <InputNumber min={min} max={max} step={step} suffix={unit} style={{ width: 200 }} />
    </Form.Item>
  );
}

/** One card = one save: sends only its sections; the server checks every range again. */
function SectionCard({
  title,
  description,
  sections,
  settings,
  children,
  prepare = (values) => values,
  savedText = "Applies to the next visit.",
}: {
  title: string;
  description: string;
  sections: Section[];
  settings: Settings;
  children: ReactNode;
  /** Shapes the form values before saving (e.g. drop settings a question type doesn't use). */
  prepare?: (values: Record<string, unknown>) => Record<string, unknown>;
  savedText?: string;
}) {
  const [form] = Form.useForm();
  const { message } = App.useApp();
  const save = useSaveSettings();
  const [dirty, setDirty] = useState(false);
  const initial = Object.fromEntries(sections.map((s) => [s, settings[s]]));
  const last = settings.changes
    .filter((c) => (sections as string[]).includes(c.section))
    .sort((a, b) => b.updated_at.localeCompare(a.updated_at))[0];

  return (
    <Card title={title} className="settings-card">
      <p className="muted-small settings-description">{description}</p>
      <Form
        form={form}
        layout="vertical"
        initialValues={initial}
        requiredMark={false}
        onValuesChange={() => setDirty(true)}
        onFinish={async (values: Record<string, unknown>) => {
          try {
            await save.mutateAsync(prepare(values));
            setDirty(false);
            void message.success(`${title} saved. ${savedText}`);
          } catch {
            // Shown below the form.
          }
        }}
      >
        {children}
        {save.error && (
          <Banner
            type="error"
            showIcon
            title={errorMessage(save.error)}
            style={{ marginBottom: 16 }}
          />
        )}
        <Space wrap>
          <Button type="primary" htmlType="submit" loading={save.isPending} disabled={!dirty}>
            Save {title.toLowerCase()}
          </Button>
          <Button
            disabled={!dirty || save.isPending}
            onClick={() => {
              form.resetFields();
              save.reset();
              setDirty(false);
            }}
          >
            Undo changes
          </Button>
          {last && (
            <span className="muted-small">
              Last changed {formatDateTime(last.updated_at)}
              {last.updated_by ? ` by ${last.updated_by.full_name}` : ""}
            </span>
          )}
        </Space>
      </Form>
    </Card>
  );
}

/** Settings (E12-11): the business rules, in plain words. Admins only. */
export default function SettingsPage() {
  const { data, isLoading, error, refetch } = useSettings();

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Settings</h1>
          <p>The rules visits are checked against. Changes apply to the next visit.</p>
        </div>
      </header>
      {isLoading && <Skeleton active paragraph={{ rows: 8 }} />}
      {error && (
        <Banner
          type="error"
          showIcon
          title={errorMessage(error)}
          action={<Button onClick={() => void refetch()}>Try again</Button>}
        />
      )}
      {data && (
        <div className="settings-grid" data-tour="settings">
          <SectionCard
            title="Location"
            description="How close a visit must be to where the console was registered."
            sections={["geofence", "location"]}
            settings={data}
          >
            <NumberField
              section="geofence"
              field="default_radius_m"
              label="Allowed distance"
              help="A visit farther than this from the recorded position is an exception (unless the console has its own distance)."
              min={10}
              max={5000}
              unit="m"
            />
            <NumberField
              section="location"
              field="weak_accuracy_m"
              label="Weak GPS above"
              help="Visits and registrations with a less accurate position are flagged for review."
              min={5}
              max={500}
              unit="m"
            />
          </SectionCard>

          <SectionCard
            title="Photos"
            description="When a photo is too blurry, too dark or too bright, or not taken during the visit."
            sections={["photos"]}
            settings={data}
          >
            <NumberField
              section="photos"
              field="min_blur_score"
              label="Blurry below"
              help="Sharpness score; higher is stricter. 60 suits most phones."
              min={0}
              max={1000}
            />
            <NumberField
              section="photos"
              field="min_brightness"
              label="Too dark below"
              help="Average brightness, 0 (black) to 255 (white)."
              min={0}
              max={254}
            />
            <NumberField
              section="photos"
              field="max_brightness"
              label="Too bright above"
              help="Washed out or flash glare."
              min={1}
              max={255}
            />
            <NumberField
              section="photos"
              field="max_photo_age_min"
              label="Photo must be taken within"
              help="Older photos are flagged: the photo should be taken during the visit."
              min={1}
              max={1440}
              unit="min"
            />
          </SectionCard>

          <SectionCard
            title="Visits"
            description="When a console is overdue, and when repeated problems raise an alert."
            sections={["verification", "anomalies"]}
            settings={data}
          >
            <NumberField
              section="verification"
              field="overdue_after_days"
              label="Overdue after"
              help="A console with no visit for this long is listed as overdue and raises an alert."
              min={1}
              max={730}
              unit="days"
            />
            <NumberField
              section="anomalies"
              field="window_days"
              label="Look back over"
              help="The period the two limits below are counted in."
              min={1}
              max={90}
              unit="days"
            />
            <NumberField
              section="anomalies"
              field="max_manual_entries"
              label="Consoles picked from the list (no tag, no label)"
              help="More than this, by one engineer or on one console, is an exception."
              min={1}
              max={100}
            />
            <NumberField
              section="anomalies"
              field="max_exceptions"
              label="Exceptions before a 'repeated problems' alert"
              help="On one console or by one engineer."
              min={1}
              max={100}
            />
          </SectionCard>

          <SectionCard
            title="Console models"
            description="Model numbers (REF on the label) the client operates. Others are flagged."
            sections={["console_models"]}
            settings={data}
          >
            <Form.Item
              name={["console_models", "allowed_ref_numbers"]}
              label="Allowed model numbers"
              extra="Type a model number and press Enter. Leave empty to accept any model."
            >
              <Select
                mode="tags"
                aria-label="Allowed model numbers"
                tokenSeparators={[","]}
                open={false}
                style={{ maxWidth: 420 }}
              />
            </Form.Item>
          </SectionCard>

          <SectionCard
            title="Alert emails and SMS"
            description="Sent to every active administrator when an alert is raised."
            sections={["notifications"]}
            settings={data}
          >
            <Space size={32} wrap align="start">
              <div>
                <Form.Item
                  name={["notifications", "email_enabled"]}
                  label="Email"
                  valuePropName="checked"
                >
                  <Switch aria-label="Send alert emails" />
                </Form.Item>
                <Form.Item name={["notifications", "email_min_severity"]} label="Email for">
                  <Select
                    aria-label="Email for"
                    options={SEVERITY_OPTIONS}
                    style={{ width: 240 }}
                  />
                </Form.Item>
              </div>
              <div>
                <Form.Item
                  name={["notifications", "sms_enabled"]}
                  label="SMS"
                  valuePropName="checked"
                >
                  <Switch aria-label="Send alert SMS" />
                </Form.Item>
                <Form.Item name={["notifications", "sms_min_severity"]} label="SMS for">
                  <Select aria-label="SMS for" options={SEVERITY_OPTIONS} style={{ width: 240 }} />
                </Form.Item>
              </div>
            </Space>
          </SectionCard>

          <SectionCard
            title="Extra questions"
            description="Your own questions on the field forms, answered by sales at registration and/or by engineers at verification. Answers show on the console page and in the CSV downloads."
            sections={["extra_fields"]}
            settings={data}
            prepare={prepareExtraFields}
            savedText="The field forms show the new questions next time they are opened."
          >
            <ExtraQuestionsFields />
          </SectionCard>

          <SectionCard
            title="Data retention"
            description="Personal data that is no longer needed is deleted automatically (daily). Visits, photos and the audit trail are kept."
            sections={["retention"]}
            settings={data}
          >
            <NumberField
              section="retention"
              field="notifications_days"
              label="Keep sent alert emails and SMS for"
              help="They contain administrators' email addresses and phone numbers."
              min={7}
              max={3650}
              unit="days"
            />
            <NumberField
              section="retention"
              field="sessions_days"
              label="Keep expired sign-in sessions for"
              help="Device and network details of past sign-ins, counted from when they expired."
              min={1}
              max={365}
              unit="days"
            />
          </SectionCard>
        </div>
      )}
    </div>
  );
}
