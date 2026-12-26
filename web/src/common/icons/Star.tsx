import React from "react";

interface StarProps {
  fillWidth: number;
  height: number;
  color?: string;
  strokeColor?: string;
}

const Star: React.FC<StarProps> = ({ fillWidth, height, color = "#ED8A19", strokeColor = "black" }) => {
  // Only a partly filled star needs the gradient; every station card has a
  // whole one, and the defs would be four more elements each.
  const isPartial = fillWidth > 0 && fillWidth < 1;
  const fillPercentage = `${fillWidth * 100}%`;
  // Id derived from the gradient's own inputs, not useId: useId is
  // position-derived, and the pre-painted favourites section
  // (FavoritesPrepaint.astro) shifts sibling positions at hydration, which
  // would desync every star's server/client id. Equal inputs share one def;
  // url(#) resolves to the first identical one.
  const gradientId = `starGradient-${fillPercentage}-${color}`.replace(
    /[^a-zA-Z0-9_-]/g,
    "_",
  );

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      height={`${height}px`}
      width={`${height}px`}
      viewBox="0 0 47.94 47.94"
    >
      {isPartial && (
        <defs>
          <linearGradient id={gradientId}>
            <stop offset={fillPercentage} stopColor={color} />
            <stop offset={fillPercentage} stopColor="white" />
          </linearGradient>
        </defs>
      )}
      <path
        fill={isPartial ? `url(#${gradientId})` : fillWidth > 0 ? color : "white"}
        stroke={strokeColor}
        strokeWidth="1"
        d="M26.285,2.486l5.407,10.956c0.376,0.762,1.103,1.29,1.944,1.412l12.091,1.757  c2.118,0.308,2.963,2.91,1.431,4.403l-8.749,8.528c-0.608,0.593-0.886,1.448-0.742,2.285l2.065,12.042  c0.362,2.109-1.852,3.717-3.746,2.722l-10.814-5.685c-0.752-0.395-1.651-0.395-2.403,0l-10.814,5.685  c-1.894,0.996-4.108-0.613-3.746-2.722l2.065-12.042c0.144-0.837-0.134-1.692-0.742-2.285l-8.749-8.528  c-1.532-1.494-0.687-4.096,1.431-4.403l12.091-1.757c0.841-0.122,1.568-0.65,1.944-1.412l5.407-10.956  C22.602,0.567,25.338,0.567,26.285,2.486z"
      />
    </svg>
  );
};

export default Star;
