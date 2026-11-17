import { errorMessage } from "@geo/api-client";
import { Alert as Banner, App, Button, Drawer, Form, Input, InputNumber, Space } from "antd";

import { useUpdateHospital, type Hospital } from "./queries";

interface FormValues {
  name: string;
  city: string;
  state?: string;
  pincode?: string;
  address?: string;
  region?: string;
  lat?: number | null;
  lng?: number | null;
}

const optional = (v?: string) => (v?.trim() ? v.trim() : null);

/** Edit a hospital's master record (admin). Coordinates come in pairs. */
export function HospitalDrawer({ hospital, onClose }: { hospital: Hospital; onClose: () => void }) {
  const [form] = Form.useForm<FormValues>();
  const { message } = App.useApp();
  const update = useUpdateHospital();

  return (
    <Drawer
      open
      title={`Edit ${hospital.name}`}
      size={460}
      onClose={onClose}
      destroyOnHidden
      footer={
        <Space>
          <Button type="primary" loading={update.isPending} onClick={() => form.submit()}>
            Save changes
          </Button>
          <Button onClick={onClose}>Cancel</Button>
        </Space>
      }
    >
      <Form<FormValues>
        form={form}
        layout="vertical"
        requiredMark={false}
        initialValues={{
          name: hospital.name,
          city: hospital.city,
          state: hospital.state ?? undefined,
          pincode: hospital.pincode ?? undefined,
          address: hospital.address ?? undefined,
          region: hospital.region ?? undefined,
          lat: hospital.lat,
          lng: hospital.lng,
        }}
        onFinish={async (values) => {
          try {
            await update.mutateAsync({
              id: hospital.id,
              body: {
                name: values.name.trim(),
                city: values.city.trim(),
                state: optional(values.state),
                pincode: optional(values.pincode),
                address: optional(values.address),
                region: optional(values.region),
                lat: values.lat ?? null,
                lng: values.lng ?? null,
              },
            });
            void message.success(`${values.name} saved`);
            onClose();
          } catch {
            // Shown in the drawer.
          }
        }}
      >
        <Form.Item name="name" label="Name" rules={[{ required: true, min: 2, max: 200 }]}>
          <Input maxLength={200} />
        </Form.Item>
        <Form.Item name="city" label="City" rules={[{ required: true, min: 2, max: 100 }]}>
          <Input maxLength={100} />
        </Form.Item>
        <Form.Item name="address" label="Address">
          <Input.TextArea rows={2} maxLength={500} />
        </Form.Item>
        <Space wrap>
          <Form.Item name="state" label="State">
            <Input maxLength={100} />
          </Form.Item>
          <Form.Item
            name="pincode"
            label="PIN code"
            rules={[{ pattern: /^\d{6}$/, message: "6 digits" }]}
          >
            <Input maxLength={6} inputMode="numeric" style={{ width: 120 }} />
          </Form.Item>
          <Form.Item name="region" label="Region">
            <Input maxLength={60} style={{ width: 140 }} />
          </Form.Item>
        </Space>
        <Space wrap>
          <Form.Item
            name="lat"
            label="Latitude"
            dependencies={["lng"]}
            rules={[
              ({ getFieldValue }) => ({
                validator: (_, value: number | null | undefined) =>
                  (value == null) === (getFieldValue("lng") == null)
                    ? Promise.resolve()
                    : Promise.reject(new Error("Enter both or neither")),
              }),
            ]}
          >
            <InputNumber min={-90} max={90} step={0.0001} style={{ width: 160 }} />
          </Form.Item>
          <Form.Item name="lng" label="Longitude">
            <InputNumber min={-180} max={180} step={0.0001} style={{ width: 160 }} />
          </Form.Item>
        </Space>
        {update.error && <Banner type="error" showIcon title={errorMessage(update.error)} />}
      </Form>
    </Drawer>
  );
}
