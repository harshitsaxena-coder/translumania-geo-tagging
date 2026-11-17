import { DeleteOutlined, PlusOutlined } from "@ant-design/icons";
import { Button, Card, Form, Input, InputNumber, Select, Space, Switch } from "antd";

import { MAX_QUESTIONS, newKey, TYPE_OPTIONS, WHERE_OPTIONS } from "./questionForm";

/** The question list inside the Settings card (E12-15). */
export function ExtraQuestionsFields() {
  return (
    <Form.List name={["extra_fields", "fields"]}>
      {(items, { add, remove }) => (
        <Space orientation="vertical" size={12} style={{ width: "100%" }}>
          {items.length === 0 && <p className="muted-small">No extra questions yet.</p>}
          {items.map(({ key, name }, index) => (
            <Card
              key={key}
              size="small"
              title={`Question ${index + 1}`}
              extra={
                <Button
                  size="small"
                  type="text"
                  danger
                  icon={<DeleteOutlined />}
                  aria-label={`Remove question ${index + 1}`}
                  onClick={() => remove(name)}
                />
              }
            >
              <Form.Item name={[name, "key"]} hidden>
                <Input />
              </Form.Item>
              <Form.Item
                name={[name, "label"]}
                label="Question"
                rules={[{ required: true, min: 2, max: 80, message: "2-80 characters" }]}
              >
                <Input
                  maxLength={80}
                  placeholder="e.g. UPS connected"
                  aria-label={`Question ${index + 1}`}
                />
              </Form.Item>
              <Space wrap align="start">
                <Form.Item name={[name, "type"]} label="Answer" rules={[{ required: true }]}>
                  <Select
                    options={TYPE_OPTIONS}
                    style={{ width: 190 }}
                    aria-label={`Answer type ${index + 1}`}
                  />
                </Form.Item>
                <Form.Item name={[name, "where"]} label="Asked on" rules={[{ required: true }]}>
                  <Select
                    options={WHERE_OPTIONS}
                    style={{ width: 250 }}
                    aria-label={`Asked on ${index + 1}`}
                  />
                </Form.Item>
                <Form.Item name={[name, "required"]} label="Required" valuePropName="checked">
                  <Switch aria-label={`Required ${index + 1}`} />
                </Form.Item>
                <Form.Item name={[name, "active"]} label="Shown" valuePropName="checked">
                  <Switch aria-label={`Shown ${index + 1}`} />
                </Form.Item>
              </Space>
              <Form.Item noStyle shouldUpdate>
                {({ getFieldValue }) => {
                  const type = getFieldValue(["extra_fields", "fields", name, "type"]) as string;
                  if (type === "choice")
                    return (
                      <Form.Item
                        name={[name, "options"]}
                        label="Choices"
                        extra="Type a choice and press Enter (2-20)."
                        rules={[{ type: "array", min: 2, max: 20, message: "2-20 choices" }]}
                      >
                        <Select
                          mode="tags"
                          open={false}
                          tokenSeparators={[","]}
                          aria-label={`Choices ${index + 1}`}
                        />
                      </Form.Item>
                    );
                  if (type === "number")
                    return (
                      <Space wrap>
                        <Form.Item name={[name, "min"]} label="Lowest allowed">
                          <InputNumber aria-label={`Lowest ${index + 1}`} />
                        </Form.Item>
                        <Form.Item name={[name, "max"]} label="Highest allowed">
                          <InputNumber aria-label={`Highest ${index + 1}`} />
                        </Form.Item>
                      </Space>
                    );
                  return null;
                }}
              </Form.Item>
            </Card>
          ))}
          <Button
            icon={<PlusOutlined />}
            disabled={items.length >= MAX_QUESTIONS}
            onClick={() =>
              add({ key: newKey(), type: "text", where: "both", required: false, active: true })
            }
          >
            Add a question{items.length >= MAX_QUESTIONS ? ` (at most ${MAX_QUESTIONS})` : ""}
          </Button>
        </Space>
      )}
    </Form.List>
  );
}
