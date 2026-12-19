/* elPropertyList (ui/components/property_list.html): "Show more" shows the rows after the sixth (the third on a
 * phone); "Show less" folds them again. */
export function propertyList() {
  return {
    more: false,
    toggle() {
      this.more = !this.more;
    },
  };
}
