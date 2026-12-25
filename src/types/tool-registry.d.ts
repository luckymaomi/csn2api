type ToolStatus = "done" | "wip";
type ToolHomepageState = "enabled" | "beta" | "paused" | "cooling";

interface ToolItem {
  name: string;
  desc: string;
  entry: string;
  status: ToolStatus;
  homepageState?: ToolHomepageState;
}

