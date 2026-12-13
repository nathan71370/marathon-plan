// A detail (session, review) opens as a side sheet over the current page. The
// URL still changes, so the back button closes the sheet and a reload or a
// notification link shows the same detail as a full page.
import { goto, preloadData } from "$app/navigation";

type Kind = NonNullable<App.PageState["detail"]>["kind"];

/** Click handler for `<a href="/workout/12">` or `<a href="/bilans/abc">`. */
export async function openDetail(e: MouseEvent, kind: Kind): Promise<void> {
  // Let the browser handle new-tab clicks.
  if (e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || e.button !== 0) return;
  e.preventDefault();
  const href = (e.currentTarget as HTMLAnchorElement).href;
  const result = await preloadData(href);
  if (result.type === "loaded" && result.status === 200) {
    // Shallow: the URL and page.state change, the page underneath stays.
    goto(href, { shallow: true, state: { detail: { kind, data: result.data } as App.PageState["detail"] } });
  } else {
    goto(href);
  }
}
