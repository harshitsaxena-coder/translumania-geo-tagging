import { unwrap, type components } from "@geo/api-client";
import { keepPreviousData, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { useGeo } from "@geo/react-session";

export type UserCreate = components["schemas"]["UserCreate"];
export type UserUpdate = components["schemas"]["UserUpdate"];
export type UserRole = components["schemas"]["Role"];

export interface UserFilters {
  q?: string;
  role?: UserRole;
  active?: boolean;
  limit: number;
  offset: number;
}

const usersKey = ["users"] as const;

export function useUsers(filters: UserFilters, enabled = true) {
  const { api } = useGeo();
  return useQuery({
    enabled,
    queryKey: [...usersKey, filters],
    queryFn: async ({ signal }) =>
      unwrap(await api.GET("/api/v1/users", { params: { query: filters }, signal })),
    placeholderData: keepPreviousData, // keep the table populated while the next page loads
  });
}

export function useCreateUser() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: UserCreate) => unwrap(await api.POST("/api/v1/users", { body })),
    onSuccess: () => client.invalidateQueries({ queryKey: usersKey }),
  });
}

export function useUpdateUser() {
  const { api } = useGeo();
  const client = useQueryClient();
  return useMutation({
    mutationFn: async ({ id, body }: { id: string; body: UserUpdate }) =>
      unwrap(
        await api.PATCH("/api/v1/users/{user_id}", { params: { path: { user_id: id } }, body }),
      ),
    onSuccess: () => client.invalidateQueries({ queryKey: usersKey }),
  });
}

export function useResetPassword() {
  const { api } = useGeo();
  return useMutation({
    mutationFn: async ({ id, newPassword }: { id: string; newPassword: string }) =>
      unwrap(
        await api.POST("/api/v1/users/{user_id}/reset-password", {
          params: { path: { user_id: id } },
          body: { new_password: newPassword },
        }),
      ),
  });
}
