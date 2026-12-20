import { useCallback, useEffect, useMemo, useState } from 'react'
import {
  AlertCircle,
  ArrowRight,
  Building2,
  Loader2,
  MessageSquareWarning,
  RotateCcw,
  Search,
} from 'lucide-react'
import { Link } from 'react-router-dom'
import {
  ComplaintPriorityBadge,
  ComplaintStatusBadge,
} from '../../components/tenant/ComplaintBadges.tsx'
import { useAuth } from '../../context/AuthContext.tsx'
import { useOwnerApiError } from '../../hooks/useOwnerApiError.ts'
import { complaintApi, propertyApi } from '../../lib/api.ts'
import {
  COMPLAINT_CATEGORY_OPTIONS,
  COMPLAINT_PRIORITY_OPTIONS,
  COMPLAINT_STATUS_ORDER,
  formatCategory,
  formatDateTime,
  formatStatus,
  type ComplaintCategory,
  type ComplaintPriority,
  type ComplaintStatus,
  type OwnerComplaint,
} from '../../types/complaint.ts'
import type { Property } from '../../types/property.ts'

export default function OwnerComplaintsPage() {
  const { token, user } = useAuth()
  const handleApiError = useOwnerApiError()

  const [complaints, setComplaints] = useState<OwnerComplaint[]>([])
  const [properties, setProperties] = useState<Property[]>([])

  // Filters
  const [propertyFilter, setPropertyFilter] = useState('')
  const [categoryFilter, setCategoryFilter] = useState<ComplaintCategory | ''>('')
  const [priorityFilter, setPriorityFilter] = useState<ComplaintPriority | ''>('')
  const [statusFilter, setStatusFilter] = useState<ComplaintStatus | ''>('')
  const [searchQuery, setSearchQuery] = useState('')

  const [isLoading, setIsLoading] = useState(true)
  const [errorMessage, setErrorMessage] = useState<string | null>(null)

  const loadProperties = useCallback(async () => {
    if (!token) return
    try {
      const list = await propertyApi.list(token)
      setProperties(list)
    } catch (error) {
      setErrorMessage(handleApiError(error, 'Unable to load properties filter.'))
    }
  }, [handleApiError, token])

  const loadComplaints = useCallback(async () => {
    if (!token) return
    setIsLoading(true)
    setErrorMessage(null)
    try {
      const list = await complaintApi.listOwnerComplaints(token, {
        property_id: propertyFilter || undefined,
        category: categoryFilter || undefined,
        priority: priorityFilter || undefined,
        status: statusFilter || undefined,
      })
      setComplaints(list)
    } catch (error) {
      setErrorMessage(handleApiError(error, 'Unable to load complaints.'))
    } finally {
      setIsLoading(false)
    }
  }, [categoryFilter, handleApiError, priorityFilter, propertyFilter, statusFilter, token])

  useEffect(() => {
    loadProperties()
  }, [loadProperties])

  useEffect(() => {
    loadComplaints()
  }, [loadComplaints])

  const filteredComplaints = useMemo(() => {
    const query = searchQuery.trim().toLowerCase()
    if (!query) return complaints
    return complaints.filter(
      (item) =>
        item.title.toLowerCase().includes(query) ||
        item.tenant_name.toLowerCase().includes(query) ||
        item.unit_number.toLowerCase().includes(query),
    )
  }, [complaints, searchQuery])

  const hasActiveFilters = Boolean(
    propertyFilter || categoryFilter || priorityFilter || statusFilter || searchQuery.trim(),
  )

  function clearFilters() {
    setPropertyFilter('')
    setCategoryFilter('')
    setPriorityFilter('')
    setStatusFilter('')
    setSearchQuery('')
  }

  const selectClass =
    'rounded-xl border border-slate-300 bg-white px-3 py-2 text-sm text-slate-700 focus:border-blue-600 focus:outline-none focus:ring-2 focus:ring-blue-600/20'

  return (
    <div className="space-y-6">
      {/* Search & Filters */}
      <section className="rounded-2xl border border-slate-200/90 bg-white p-4 shadow-xs sm:p-5">
        <div className="flex flex-col gap-3 lg:flex-row lg:items-center lg:justify-between">
          <div className="relative flex-1 lg:max-w-sm">
            <Search className="pointer-events-none absolute left-3.5 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
            <input
              type="search"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder="Search title, tenant name, or unit…"
              className="w-full rounded-xl border border-slate-300 bg-slate-50/50 py-2 pl-10 pr-4 text-sm text-slate-900 placeholder:text-slate-400 focus:border-blue-600 focus:bg-white focus:outline-none focus:ring-2 focus:ring-blue-600/20"
            />
          </div>

          <div className="grid grid-cols-2 gap-2.5 sm:flex sm:flex-wrap sm:items-center">
            <select
              aria-label="Filter by property"
              value={propertyFilter}
              onChange={(e) => setPropertyFilter(e.target.value)}
              className={selectClass}
            >
              <option value="">All properties</option>
              {properties.map((p) => (
                <option key={p.id} value={p.id}>
                  {p.property_name}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by category"
              value={categoryFilter}
              onChange={(e) =>
                setCategoryFilter(e.target.value as ComplaintCategory | '')
              }
              className={selectClass}
            >
              <option value="">All categories</option>
              {COMPLAINT_CATEGORY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by priority"
              value={priorityFilter}
              onChange={(e) =>
                setPriorityFilter(e.target.value as ComplaintPriority | '')
              }
              className={selectClass}
            >
              <option value="">All priorities</option>
              {COMPLAINT_PRIORITY_OPTIONS.map((opt) => (
                <option key={opt.value} value={opt.value}>
                  {opt.label}
                </option>
              ))}
            </select>

            <select
              aria-label="Filter by status"
              value={statusFilter}
              onChange={(e) =>
                setStatusFilter(e.target.value as ComplaintStatus | '')
              }
              className={selectClass}
            >
              <option value="">All statuses</option>
              {COMPLAINT_STATUS_ORDER.map((status) => (
                <option key={status} value={status}>
                  {formatStatus(status)}
                </option>
              ))}
            </select>

            {hasActiveFilters && (
              <button
                type="button"
                onClick={clearFilters}
                className="col-span-2 inline-flex items-center justify-center gap-1.5 rounded-xl border border-slate-300 bg-slate-50 px-3 py-2 text-xs font-semibold text-slate-700 hover:bg-slate-100"
              >
                <RotateCcw className="h-3.5 w-3.5" />
                Reset
              </button>
            )}
          </div>
        </div>
      </section>

      {errorMessage && (
        <div
          role="alert"
          className="flex items-start gap-2.5 rounded-xl border border-red-200 bg-red-50 px-4 py-3 text-sm text-red-700"
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0 text-red-600" />
          <span className="flex-1">{errorMessage}</span>
          <button
            type="button"
            onClick={loadComplaints}
            className="text-xs font-semibold underline hover:text-red-900"
          >
            Retry
          </button>
        </div>
      )}

      {/* Complaints Table */}
      <section className="overflow-hidden rounded-2xl border border-slate-200/90 bg-white shadow-xs">
        <div className="flex items-center justify-between border-b border-slate-100 px-6 py-4">
          <div>
            <h2 className="text-base font-bold text-navy-900">
              Property Complaints
            </h2>
            <p className="text-xs text-slate-500">
              Live complaints from residents across your owned properties
            </p>
          </div>
          <span className="rounded-full bg-slate-100 px-2.5 py-0.5 text-xs font-semibold text-slate-600">
            {isLoading ? '…' : filteredComplaints.length}
          </span>
        </div>

        {isLoading ? (
          <div className="flex items-center justify-center gap-2 px-6 py-20 text-sm text-slate-500">
            <Loader2 className="h-5 w-5 animate-spin text-blue-600" />
            Loading complaints…
          </div>
        ) : filteredComplaints.length === 0 && !errorMessage ? (
          <div className="px-6 py-16 text-center">
            <span className="mx-auto flex h-14 w-14 items-center justify-center rounded-2xl bg-blue-50 text-blue-600 ring-1 ring-blue-100">
              <MessageSquareWarning className="h-7 w-7" strokeWidth={1.8} />
            </span>
            <h3 className="mt-5 text-base font-semibold text-navy-900">
              {hasActiveFilters
                ? 'No complaints match your filters'
                : 'No complaints received yet'}
            </h3>
            <p className="mx-auto mt-1.5 max-w-md text-sm text-slate-500">
              {hasActiveFilters
                ? 'Try clearing or adjusting the search and filter selections.'
                : 'When tenants submit maintenance issues from their portal, they will appear here.'}
            </p>
            {hasActiveFilters && (
              <button
                type="button"
                onClick={clearFilters}
                className="mt-5 inline-flex items-center gap-1.5 rounded-xl bg-navy-900 px-4 py-2 text-sm font-semibold text-white hover:bg-navy-800"
              >
                <RotateCcw className="h-4 w-4" />
                Clear Filters
              </button>
            )}
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full min-w-[900px] text-left text-sm">
              <thead className="border-b border-slate-100 bg-slate-50/70 text-xs font-semibold uppercase tracking-wider text-slate-500">
                <tr>
                  <th className="px-6 py-3">Complaint</th>
                  <th className="px-6 py-3">Tenant</th>
                  <th className="px-6 py-3">Property &amp; Unit</th>
                  <th className="px-6 py-3">Category</th>
                  <th className="px-6 py-3">Priority</th>
                  <th className="px-6 py-3">Status</th>
                  <th className="px-6 py-3">Submitted</th>
                  <th className="px-6 py-3 text-right">Action</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-slate-100">
                {filteredComplaints.map((complaint) => (
                  <tr
                    key={complaint.id}
                    className="transition-colors hover:bg-slate-50/70"
                  >
                    <td className="px-6 py-4">
                      {(() => {
                        const ownerLang = (user?.preferred_language || 'en').toLowerCase().split('-')[0]
                        const txLang = (complaint.owner_language_code || '').toLowerCase().split('-')[0]
                        const showTx =
                          complaint.translation_status === 'DONE' &&
                          Boolean(complaint.owner_language_title) &&
                          (!txLang || txLang === ownerLang)
                        return showTx ? (
                          <div>
                            <p className="font-semibold text-navy-900">
                              {complaint.owner_language_title}
                            </p>
                            <p className="mt-0.5 text-xs text-slate-400">
                              {complaint.title}
                            </p>
                          </div>
                        ) : (
                          <p className="font-semibold text-navy-900">
                            {complaint.title}
                          </p>
                        )
                      })()}
                    </td>
                    <td className="px-6 py-4">
                      <p className="font-medium text-navy-900">
                        {complaint.tenant_name}
                      </p>
                      <p className="text-xs text-slate-500">
                        {complaint.tenant_email || complaint.tenant_phone || 'Phone-only account'}
                      </p>
                    </td>
                    <td className="px-6 py-4">
                      <p className="flex items-center gap-1.5 font-medium text-navy-900">
                        <Building2 className="h-3.5 w-3.5 text-slate-400" />
                        {complaint.property_name}
                      </p>
                      <p className="text-xs text-slate-500">
                        {complaint.block_name ? `${complaint.block_name} · ` : ''}
                        Unit {complaint.unit_number}
                      </p>
                    </td>
                    <td className="px-6 py-4 text-xs font-medium text-slate-700">
                      {formatCategory(complaint.category)}
                    </td>
                    <td className="px-6 py-4">
                      <ComplaintPriorityBadge priority={complaint.priority} />
                    </td>
                    <td className="px-6 py-4">
                      <ComplaintStatusBadge status={complaint.status} />
                    </td>
                    <td className="px-6 py-4 text-xs text-slate-600">
                      {formatDateTime(complaint.created_at)}
                    </td>
                    <td className="px-6 py-4 text-right">
                      <Link
                        to={`/owner/complaints/${complaint.id}`}
                        className="inline-flex items-center gap-1 text-xs font-semibold text-blue-600 hover:text-blue-700"
                      >
                        Details
                        <ArrowRight className="h-3.5 w-3.5" />
                      </Link>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </section>
    </div>
  )
}
