import { useQuery } from "@tanstack/react-query"
import { HeartbeatApi } from "./heatbeatApi"

export const HEARTBEAT_QUERY_KEY = ["heartbeat"] as const

export const useHeartbeat = () => {
  return useQuery({
    queryFn: HeartbeatApi.check,
    queryKey: HEARTBEAT_QUERY_KEY,
  })
}
