import type { Role } from '@/api/types';

/** ADMIN and ANALYST may change things; VIEWER only watches (ARCHITECTURE.md endpoint table). */
export const OPERATORS: readonly Role[] = ['ADMIN', 'ANALYST'];

export const canOperate = (role: Role | undefined): boolean =>
  role !== undefined && OPERATORS.includes(role);
