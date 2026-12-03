import { ContentChildren, Component, QueryList, ChangeDetectionStrategy } from '@angular/core';
import { GpfTableSubheaderComponent } from './subheader.component';

@Component({
  selector: 'gpf-table-header',
  template: '',
  changeDetection: ChangeDetectionStrategy.Eager,
  standalone: false
})
export class GpfTableContentHeaderComponent extends GpfTableSubheaderComponent {
  @ContentChildren(GpfTableSubheaderComponent) public subcolumnsChildren: QueryList<GpfTableSubheaderComponent>;
}
