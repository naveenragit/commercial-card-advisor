import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  getSortedRowModel,
  type SortingState,
  useReactTable,
} from "@tanstack/react-table";
import { ArrowUpDown, Columns3 } from "lucide-react";
import { useState } from "react";

import { Dialog, DialogContent, DialogTrigger } from "../../components/ui/dialog";
import type { CommercialCardProduct } from "../../types/domain";

type ComparableProduct = Pick<
  CommercialCardProduct,
  "annualFeeAmount" | "category" | "controls" | "name" | "rewardType" | "tradeoffs"
>;

const columnHelper = createColumnHelper<ComparableProduct>();
const columns = [
  columnHelper.accessor("name", {
    header: "Product",
    cell: ({ getValue, row }) => (
      <div className="comparison-product">
        <strong>{getValue()}</strong>
        <span>{row.original.category.replaceAll("_", " ")}</span>
      </div>
    ),
  }),
  columnHelper.accessor("annualFeeAmount", {
    header: "Annual fee",
    cell: ({ getValue }) => `$${Number(getValue()).toFixed(0)}`,
  }),
  columnHelper.accessor("rewardType", {
    header: "Rewards",
    cell: ({ getValue }) => getValue().replaceAll("_", " "),
  }),
  columnHelper.accessor("controls", {
    header: "Controls",
    enableSorting: false,
    cell: ({ getValue }) => getValue().slice(0, 2).join(", "),
  }),
  columnHelper.accessor("tradeoffs", {
    header: "Tradeoff",
    enableSorting: false,
    cell: ({ getValue }) => (getValue()[0] ?? "").replace(/\bfictional\b\s*/gi, "").trim(),
  }),
];

export function ProductComparison({ products }: { products: ComparableProduct[] }) {
  const [sorting, setSorting] = useState<SortingState>([]);
  const table = useReactTable({
    columns,
    data: products,
    getCoreRowModel: getCoreRowModel(),
    getSortedRowModel: getSortedRowModel(),
    onSortingChange: setSorting,
    state: { sorting },
  });

  return (
    <Dialog>
      <DialogTrigger asChild>
        <button className="primary-button" type="button">
          <Columns3 aria-hidden="true" size={17} /> Compare products
        </button>
      </DialogTrigger>
      <DialogContent
        className="comparison-dialog"
        title="Compare products"
        description="Review fees, rewards, controls, and a material tradeoff. This is not an offer or approval."
      >
        <div className="table-scroll comparison-table">
          <table>
            <thead>
              {table.getHeaderGroups().map((group) => (
                <tr key={group.id}>
                  {group.headers.map((header) => (
                    <th key={header.id} scope="col">
                      {header.column.getCanSort() ? (
                        <button
                          aria-label={`Sort by ${String(header.column.columnDef.header)}`}
                          onClick={header.column.getToggleSortingHandler()}
                          type="button"
                        >
                          {flexRender(header.column.columnDef.header, header.getContext())}
                          <ArrowUpDown aria-hidden="true" size={14} />
                        </button>
                      ) : (
                        flexRender(header.column.columnDef.header, header.getContext())
                      )}
                    </th>
                  ))}
                </tr>
              ))}
            </thead>
            <tbody>
              {table.getRowModel().rows.map((row) => (
                <tr key={row.id}>
                  {row.getVisibleCells().map((cell) => (
                    <td key={cell.id}>
                      {flexRender(cell.column.columnDef.cell, cell.getContext())}
                    </td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </DialogContent>
    </Dialog>
  );
}