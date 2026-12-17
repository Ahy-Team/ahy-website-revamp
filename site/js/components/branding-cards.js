gsap.registerPlugin(ScrollTrigger);

function initTilesStackTilt() {
    const stacks = document.querySelectorAll(".tiles-stack-wrapper");
    if (!stacks.length) return;

    stacks.forEach((stack) => {
        const items = stack.querySelectorAll(".tiles-stack-item");
        const title = stack.querySelector(".tiles-stack-title-container");
        const total = items.length;

        // Mobile: cards flow normally (see the matching CSS), so skip the
        // pin/scroll-scrub stacking animation -- it assumes a fixed-height
        // slot, which is exactly what we removed. ScrollTrigger-based
        // reveals here fought ScrollSmoother's init timing (a trigger
        // created before ScrollSmoother measures real scroll positions can
        // end up already "satisfied" the instant it's corrected, firing on
        // load instead of on scroll). IntersectionObserver sidesteps that
        // entirely -- it watches real DOM visibility directly, independent
        // of any scroll library's state. Each card tilts up out of a
        // slight 3D rotation and settles with a small bounce (echoing the
        // rotateX the desktop stack animation already uses), then its list
        // items stagger in.
        if (window.innerWidth <= 768) {
            gsap.set(items, { clearProps: "all" });
            if (title) gsap.set(title, { clearProps: "all" });

            items.forEach((item) => {
                const listItems = item.querySelectorAll(".card-content-desc li");

                gsap.set(item, {
                    opacity: 0,
                    y: 60,
                    rotateX: -18,
                    scale: 0.92,
                    transformPerspective: 800,
                    transformOrigin: "center top",
                });
                if (listItems.length) gsap.set(listItems, { opacity: 0, y: 12 });

                const observer = new IntersectionObserver(
                    (entries) => {
                        entries.forEach((entry) => {
                            if (!entry.isIntersecting) return;
                            item.classList.add("card-step-active");
                            gsap.to(item, {
                                opacity: 1,
                                y: 0,
                                rotateX: 0,
                                scale: 1,
                                duration: 0.7,
                                ease: "back.out(1.5)",
                                onComplete: () => {
                                    // 3D transforms (rotateX/perspective) can
                                    // leave the element promoted to its own
                                    // GPU compositing layer, which sometimes
                                    // renders text very slightly blurred
                                    // compared to normal layout. Clearing the
                                    // transform-related inline styles once
                                    // settled drops it back to normal
                                    // rendering; opacity/position are already
                                    // at their final values so nothing moves.
                                    gsap.set(item, {
                                        clearProps: "transform,perspective,willChange",
                                    });
                                },
                            });
                            if (listItems.length) {
                                gsap.to(listItems, {
                                    opacity: 1,
                                    y: 0,
                                    duration: 0.4,
                                    ease: "power2.out",
                                    stagger: 0.08,
                                    delay: 0.3,
                                });
                            }
                            observer.unobserve(item);
                        });
                    },
                    { threshold: 0.15, rootMargin: "0px 0px -10% 0px" },
                );
                observer.observe(item);
            });
            return;
        }

        const depth = 0;
        const lift = 120;
        const maxRotation = 50;
        const scrollMultiplier = 0.7;

        gsap.set(stack, { perspective: 2200 });

        if (title) {
            ScrollTrigger.create({
                trigger: stack,
                start: "top top",
                end: "+=" + window.innerHeight * (total * scrollMultiplier * 1.25),
                pin: title,
                pinSpacing: false,
            });
        }

        // INITIAL POSITIONING
        items.forEach((item, i) => {
            gsap.set(item, {
                zIndex: total - i,
                transformOrigin: "center bottom",
                z: -i * depth,
                yPercent: i * 2,
                scale: 1,
                opacity: 1,
                rotateX: 0,
                force3D: true,
                transformStyle: "preserve-3d",
                backfaceVisibility: "hidden",
            });
        });

        // BIDIRECTIONAL SMOOTH SCROLL ANIMATION
        const tl = gsap.timeline({
            scrollTrigger: {
                trigger: stack,
                start: "top top",
                end: "+=" + window.innerHeight * (total * scrollMultiplier),
                scrub: true,
                pin: true,
                anticipatePin: 1,
                invalidateOnRefresh: true,
            },
        });

        // Create symmetrical transitions for smooth forward AND reverse
        items.forEach((item, i) => {
            const position = i; // No overlap - use discrete positions

            if (i < total - 1) {
                const next = items[i + 1];

                // Exit current card
                tl.to(
                    item,
                    {
                        yPercent: -lift,
                        z: depth,
                        opacity: 0,
                        rotateX: maxRotation,
                        scale: 1,
                        ease: "power1.inOut", // Symmetrical easing for both directions
                        duration: 1,
                    },
                    position,
                );

                // Enter next card (simultaneous with exit)
                tl.fromTo(
                    next,
                    {
                        yPercent: (i + 1) * 2, // Start from stacked position
                        z: -(i + 1) * depth,
                        opacity: 1,
                        rotateX: 0,
                        scale: 1,
                    },
                    {
                        yPercent: 0,
                        z: 0,
                        opacity: 1,
                        rotateX: 0,
                        scale: 1,
                        ease: "power1.inOut", // Symmetrical easing
                        duration: 1,
                    },
                    position,
                );
            }
        });
    });
}

// Initialize
if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", initTilesStackTilt);
} else {
    initTilesStackTilt();
}

// Debounced resize handler
let ourCapabilitiesResizeTimer;
window.addEventListener("resize", () => {
    clearTimeout(ourCapabilitiesResizeTimer);
    ourCapabilitiesResizeTimer = setTimeout(() => {
        ScrollTrigger.getAll().forEach((st) => st.kill());
        initTilesStackTilt();
    }, 250);
});
