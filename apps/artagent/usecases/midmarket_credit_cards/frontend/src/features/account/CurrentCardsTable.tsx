import {
  createColumnHelper,
  flexRender,
  getCoreRowModel,
  useReactTable,
} from "@tanstack/react-table";

type CurrentCard = {
  product: string;
  cards: number;
  annualSpend: string;
};

const columnHelper = createColumnHelper<CurrentCard>();
const columns = [
  columnHelper.accessor("product", { header: "Current card" }),
  columnHelper.accessor("cards", { header: "Cards" }),
  columnHelper.accessor("annualSpend", { header: "Annual spend" }),
];

export function CurrentCardsTable({ data }: { data: CurrentCard[] }) {
  const table = useReactTable({
    columns,
    data,
    getCoreRowModel: getCoreRowModel(),
  });

  return (
    <div className="table-scroll">
      <table>
        <thead>
          {table.getHeaderGroups().map((group) => (
            <tr key={group.id}>
              {group.headers.map((header) => (
                <th key={header.id} scope="col">
                  {flexRender(header.column.columnDef.header, header.getContext())}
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
  );
}