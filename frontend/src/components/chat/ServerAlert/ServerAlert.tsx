import { Alert } from "antd";
import type { SocketStatus } from "../../../api/chatSocket";
import "./ServerAlert.css";

interface Props {
  status: SocketStatus;
  error: string | null;
  onCloseError: () => void;
}

export function ServerAlert({ status, error, onCloseError }: Props) {
  if (status === "closed") {
    return (
      <div className="column">
        <Alert
          className="chat-alert"
          type="warning"
          showIcon
          message="Connection lost. Reconnecting…"
          description="If this keeps happening, check your internet connection. Some networks block live chat connections."
        />
      </div>
    );
  }
  if (!error) return null;
  return (
    <div className="column">
      <Alert className="chat-alert" type="error" showIcon message={error} closable onClose={onCloseError} />
    </div>
  );
}
