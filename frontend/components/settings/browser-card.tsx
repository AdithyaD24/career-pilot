"use client";

import { Bookmark, Copy, Puzzle } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { toast } from "sonner";

import { Button } from "@/components/ui/button";
import { Card, CardContent, CardDescription, CardHeader, CardTitle } from "@/components/ui/card";

/** Opens CareerPilot in a new tab with the current page's link, ready to fill in and save. */
function bookmarklet(origin: string) {
  return `javascript:(()=>{window.open(${JSON.stringify(`${origin}/?add=`)}+encodeURIComponent(location.href),"_blank")})()`;
}

/** Ways to save a job while browsing: a bookmarklet (any browser) and the Chrome/Edge extension. */
export function BrowserCard() {
  const [origin, setOrigin] = useState("");
  const link = useRef<HTMLAnchorElement>(null);

  useEffect(() => {
    const here = window.location.origin;
    setOrigin(here);
    // React refuses javascript: URLs in href, so the bookmarklet's address is set directly.
    link.current?.setAttribute("href", bookmarklet(here));
  }, []);

  const copyAddress = async () => {
    try {
      await navigator.clipboard.writeText(origin);
      toast.success("Address copied");
    } catch {
      toast.error("Couldn't copy. Select the address and copy it instead.");
    }
  };

  return (
    <Card>
      <CardHeader>
        <CardTitle className="flex items-center gap-2">
          <Bookmark className="size-4" /> Save jobs from your browser
        </CardTitle>
        <CardDescription>
          On any job posting, one click opens CareerPilot with the link already read. Check the details, then save.
        </CardDescription>
      </CardHeader>
      <CardContent className="grid gap-5 text-sm">
        <section className="grid gap-2">
          <h3 className="font-semibold tracking-normal">Bookmarklet (any browser)</h3>
          <p className="text-muted-foreground">
            Drag this button to your bookmarks bar. On a job posting, click the bookmark.
          </p>
          <a
            ref={link}
            className="bookmarklet"
            onClick={(event) => {
              event.preventDefault();
              toast.info("Drag the button to your bookmarks bar, then click it on a job posting.");
            }}
            draggable
          >
            <Bookmark className="size-4" aria-hidden="true" /> Save to CareerPilot
          </a>
        </section>
        <section className="grid gap-2">
          <h3 className="flex items-center gap-2 font-semibold tracking-normal">
            <Puzzle className="size-4" aria-hidden="true" /> Chrome or Edge extension
          </h3>
          <ol className="grid list-decimal gap-1 pl-5 text-muted-foreground">
            <li>
              Open <code>chrome://extensions</code> (or <code>edge://extensions</code>) and turn on{" "}
              <strong>Developer mode</strong>.
            </li>
            <li>
              Click <strong>Load unpacked</strong> and choose the <code>extension</code> folder from CareerPilot&apos;s
              code.
            </li>
            <li>In the extension&apos;s options, enter this CareerPilot address:</li>
          </ol>
          <div className="flex flex-wrap items-center gap-2">
            <code className="rounded-md border bg-muted px-2 py-1">{origin || "…"}</code>
            <Button variant="outline" size="sm" onClick={() => void copyAddress()} disabled={!origin}>
              <Copy /> Copy
            </Button>
          </div>
          <p className="text-muted-foreground">
            Then click the CareerPilot button on a posting, or right-click any link and choose{" "}
            <strong>Save link to CareerPilot</strong>.
          </p>
        </section>
      </CardContent>
    </Card>
  );
}
